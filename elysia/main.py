from __future__ import annotations

import argparse
from concurrent.futures import Future
import ctypes
from ctypes import wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
import threading
import time
import traceback

import keyboard
import numpy as np

from elysia import net
from elysia.audio.aec import EchoCanceller
from elysia.audio.chime import play_chime
from elysia.audio.ducking import AudioDucker
from elysia.audio.loopback import SpeakerLoopback
from elysia.audio.mic import MicStream, SAMPLE_RATE
from elysia.audio.mic_guard import get_other_mic_apps
from elysia.audio.stt import SpeechRecognizer
from elysia.audio.tts import TTSEngine, create_tts_from_config
from elysia.audio.vad import VADSegmenter
from elysia.audio.wake import match_wake
from elysia.brain.activity import ActivityLog
from elysia.brain.llm import LLMBrain
from elysia.brain.router import route_fast
from elysia.brain.tools import ToolRegistry
from elysia.config import DATA_DIR, ElysiaConfig, load_config
from elysia.skills import apps, spotify, system, timers

log = logging.getLogger("elysia")

_SINGLE_INSTANCE_MUTEX_NAME = "Local\\ElysiaVoiceAssistantSingleInstance"
_ERROR_ALREADY_EXISTS = 183


def _acquire_single_instance_lock() -> int | None:
    """Acquire a Windows named mutex so only one Elysia instance runs at a time."""
    if sys.platform != "win32":
        return -1
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
    if not handle:
        return -1
    if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(handle)
        return None
    return int(handle)


def _release_single_instance_lock(handle: int | None) -> None:
    if handle is None or handle <= 0 or sys.platform != "win32":
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(handle)
    except Exception:
        pass


def _setup_logging() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    log_path = DATA_DIR / "elysia.log"
    has_console = sys.stdout is not None
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    handlers: list[logging.Handler] = [
        RotatingFileHandler(log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"),
    ]
    if has_console:
        handlers.append(logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


class AssistantController:
    """Coordinates audio capture, wake-word detection, routing, LLM, TTS, and UI updates."""

    def __init__(
        self,
        cfg: ElysiaConfig,
        dry_run: bool = False,
        overlay=None,
        on_yield_changed=None,
    ) -> None:
        self.cfg = cfg
        self.dry_run = dry_run
        self.overlay = overlay
        self.on_yield_changed = on_yield_changed

        self._stop_event = threading.Event()
        self._paused = False
        self._pause_lock = threading.Lock()
        self._hotkey_event = threading.Event()
        self._speak_lock = threading.Lock()

        self.activity_log = ActivityLog(path=None if dry_run else (DATA_DIR / "activity.jsonl"))
        self.activity_log.record("woke up and got ready", kind="system")

        self.registry = ToolRegistry(cfg, dry_run=dry_run, activity_log=self.activity_log)
        self.brain = LLMBrain(cfg.llm, self.registry, activity_log=self.activity_log)

        self.loopback = SpeakerLoopback() if cfg.enable_aec else None
        self.aec = EchoCanceller() if cfg.enable_aec else None
        self.mic = MicStream(
            on_level=self._on_mic_level,
            loopback=self.loopback,
            aec=self.aec,
            prefer_wasapi=True,
        )
        self.ducker = AudioDucker(duck_factor=cfg.duck_volume_factor)
        self.idle_vad = VADSegmenter(
            aggressiveness=2,
            pre_roll_ms=300,
            silence_ms=420,
            min_voiced_frames=4,
            max_segment_s=10.0,
            min_rms=0.008,
        )
        self.vad = VADSegmenter(
            aggressiveness=2,
            pre_roll_ms=300,
            silence_ms=520,
            min_voiced_frames=3,
            max_segment_s=15.0,
            min_rms=0.005,
        )
        self.stt = SpeechRecognizer(cfg.stt)
        self.tts: TTSEngine | None = None
        try:
            self.tts = create_tts_from_config(cfg, mic=self.mic, on_level=self._on_tts_level)
        except Exception as exc:
            log.error("TTS initialization failed: %s", exc)

        timers.get_timer_manager().set_callback(self._on_timer_fired)

    def _emit_state(self, state: str) -> None:
        if self.overlay is not None:
            self.overlay.state_changed.emit(state)

    def _emit_transcript(self, text: str) -> None:
        if self.overlay is not None:
            self.overlay.transcript_changed.emit(text)

    def _emit_response(self, text: str) -> None:
        if self.overlay is not None:
            self.overlay.response_changed.emit(text)

    def _emit_followup(self, active: bool) -> None:
        if self.overlay is not None:
            self.overlay.followup_changed.emit(active)

    def _on_mic_level(self, level: float) -> None:
        if self.overlay is not None and not self.mic.muted:
            self.overlay.level_changed.emit(level)

    def _on_tts_level(self, level: float) -> None:
        if self.overlay is not None:
            self.overlay.level_changed.emit(level)

    def toggle_pause(self) -> bool:
        with self._pause_lock:
            self._paused = not self._paused
            paused = self._paused
        self.mic.muted = paused
        log.info("Listening %s", "paused" if paused else "resumed")
        return paused

    def is_paused(self) -> bool:
        with self._pause_lock:
            return self._paused

    def trigger_hotkey(self) -> None:
        log.info("Manual activation triggered (%s)", self.cfg.hotkey)
        self._hotkey_event.set()

    def _speak_reply(self, text: str) -> None:
        if not text:
            return
        with self._speak_lock:
            self._emit_state("speaking")
            self._emit_response(text)
            if self.tts is not None:
                with self.ducker.ducked():
                    self.tts.speak(text)
            else:
                log.info("Elysia (no TTS): %s", text)

    def _on_timer_fired(self, label: str, message: str) -> None:
        self._emit_transcript(f"Timer: {label}")
        self.mic.muted = True
        try:
            play_chime(repeat=3)
        finally:
            self.mic.muted = False
        self._speak_reply(message)
        self._emit_state("idle")

    def _listen_once(self, timeout_s: float = 6.0) -> str:
        self.mic.clear()
        self.mic.aec_bypass = True
        try:
            audio = self.vad.next_segment(
                self.mic.frames,
                timeout_s=timeout_s,
                stop_check=lambda: self._stop_event.is_set() or self.is_paused(),
                max_segment_s=8.0,
            )
        finally:
            self.mic.aec_bypass = False
        if audio is None or len(audio) == 0:
            return ""
        return self.stt.transcribe(audio, strict=False)

    def _confirm_dangerous(self, prompt_text: str) -> str:
        with self.ducker.ducked():
            self._speak_reply(prompt_text)
            self._emit_state("listening")
            reply = self._listen_once(timeout_s=6.0)
            if reply:
                self._emit_transcript(reply)
            return reply

    def _handle_command(self, command_text: str) -> bool:
        """Execute a command and return True if FOLLOW_UP listening should open afterward."""
        clean = command_text.strip()
        if not clean:
            return False

        log.info("Command: %r", clean)
        self._emit_transcript(clean)
        self._emit_state("thinking")

        started_media = False
        fast = route_fast(clean)
        if fast is not None:
            tool_name, tool_args = fast
            log.info("Fast-path route: %s(%s)", tool_name, tool_args)
            started_media = (tool_name == "play_music") or (
                tool_name == "media_control" and tool_args.get("action") in ("play", "resume")
            )
            reply = self.registry.execute(tool_name, tool_args, confirm_fn=self._confirm_dangerous)
            self.brain.record_turn(clean, reply)
        else:
            reply = self.brain.ask(clean, confirm_fn=self._confirm_dangerous)

        self._speak_reply(reply)
        if started_media:
            return False
        return not self.ducker.is_other_audio_playing(peak_threshold=0.003)

    def _start_background_tasks(self) -> None:
        def _bg_apps() -> None:
            try:
                apps.rescan_apps()
            except Exception as exc:
                log.warning("Background app scan failed: %s", exc)

        def _bg_ollama() -> None:
            if self.brain.is_reachable():
                log.info("Ollama reachable at %s; warming up %s...", self.cfg.llm.host, self.cfg.llm.model)
                self.brain.warm_up()
            else:
                log.warning("Ollama is not reachable at %s", self.cfg.llm.host)

        def _bg_spotify() -> None:
            if not (self.cfg.spotify.client_id or "").strip():
                return
            interval_s = max(1, int(self.cfg.spotify.library_refresh_hours)) * 3600
            while not self._stop_event.is_set():
                if net.is_online():
                    try:
                        spotify.sync_library(self.cfg.spotify)
                    except Exception as exc:
                        log.debug("Background Spotify sync error: %s", exc)
                if self._stop_event.wait(interval_s):
                    break

        threading.Thread(target=_bg_apps, daemon=True, name="bg-apps").start()
        threading.Thread(target=_bg_ollama, daemon=True, name="bg-ollama").start()
        threading.Thread(target=_bg_spotify, daemon=True, name="bg-spotify").start()

    def _register_hotkey(self) -> None:
        if not self.cfg.hotkey:
            return
        try:
            keyboard.add_hotkey(self.cfg.hotkey, self.trigger_hotkey)
            log.info("Registered global hotkey: %s", self.cfg.hotkey)
        except Exception as exc:
            log.warning("Could not register hotkey %s: %s", self.cfg.hotkey, exc)

    def _emit_yield(self, active_apps: list[str]) -> None:
        if self.on_yield_changed is not None:
            try:
                self.on_yield_changed(active_apps)
            except Exception:
                pass

    def run(self) -> None:
        self._register_hotkey()
        self._start_background_tasks()
        self.mic.start()

        follow_up_until = 0.0
        last_mic_check = 0.0
        mic_yielded = False

        try:
            while not self._stop_event.is_set():
                if self.is_paused():
                    time.sleep(0.15)
                    continue

                now = time.monotonic()

                if self.cfg.yield_mic_to_other_apps and (now - last_mic_check) >= 2.0:
                    last_mic_check = now
                    other_apps = get_other_mic_apps()
                    if other_apps:
                        if not mic_yielded or self.mic.is_running:
                            self.mic.stop()
                            mic_yielded = True
                            log.info("Yielding microphone to: %s", ", ".join(other_apps))
                            self._emit_yield(other_apps)
                    elif mic_yielded:
                        mic_yielded = False
                        if not self.mic.is_running:
                            self.mic.start()
                        log.info("Microphone resumed")
                        self._emit_yield([])

                in_followup = now < follow_up_until

                if self._hotkey_event.is_set():
                    self._hotkey_event.clear()
                    self._emit_followup(False)
                    self._emit_transcript("")
                    self._emit_state("listening")
                    was_yielded = mic_yielded
                    if was_yielded and not self.mic.is_running:
                        self.mic.start()
                    allow_followup = False
                    with self.ducker.ducked():
                        play_chime()
                        cmd = self._listen_once(timeout_s=6.0)
                        if cmd:
                            allow_followup = self._handle_command(cmd)
                    if was_yielded and get_other_mic_apps():
                        self.mic.stop()
                        allow_followup = False
                    if cmd and allow_followup:
                        follow_up_until = time.monotonic() + self.cfg.follow_up_window_s
                        self._emit_followup(True)
                    else:
                        follow_up_until = 0.0
                        self._emit_followup(False)
                        self._emit_state("idle")
                    continue

                if mic_yielded:
                    time.sleep(0.5)
                    continue

                if not self.mic.is_running:
                    self.mic.start()

                if in_followup:
                    self._emit_followup(True)
                    self._emit_state("listening")
                    remaining = max(0.2, follow_up_until - time.monotonic())
                    cmd = self._listen_once(timeout_s=remaining)
                    if self._hotkey_event.is_set():
                        continue
                    if cmd:
                        matched, rem = match_wake(cmd, self.cfg.wake_variants, self.cfg.wake_threshold)
                        actual_cmd = rem if (matched and rem) else cmd
                        if self._handle_command(actual_cmd):
                            follow_up_until = time.monotonic() + self.cfg.follow_up_window_s
                        else:
                            follow_up_until = 0.0
                            self._emit_followup(False)
                            self._emit_state("idle")
                        continue
                    # Follow-up window expired silently
                    follow_up_until = 0.0
                    self._emit_followup(False)
                    self._emit_state("idle")
                    continue

                # IDLE state: shorter max window while music plays so continuous audio doesn't block voice
                max_idle_s = 3.5 if self.ducker.is_other_audio_playing() else 7.0
                audio = self.idle_vad.next_segment(
                    self.mic.frames,
                    timeout_s=0.3,
                    stop_check=lambda: self._stop_event.is_set() or self.is_paused() or self._hotkey_event.is_set(),
                    max_segment_s=max_idle_s,
                )
                if audio is None:
                    continue

                # IDLE segments longer than 10 s are ignored as background chatter
                if len(audio) > SAMPLE_RATE * 10:
                    continue

                text = self.stt.transcribe(audio, strict=True)
                if not text:
                    continue
                log.debug("Heard (idle): %r", text)

                matched, remainder = match_wake(text, self.cfg.wake_variants, self.cfg.wake_threshold)
                if not matched:
                    continue
                log.info("Wake matched on %r -> remainder=%r", text, remainder)

                if remainder:
                    if self._handle_command(remainder):
                        follow_up_until = time.monotonic() + self.cfg.follow_up_window_s
                        self._emit_followup(True)
                    else:
                        follow_up_until = 0.0
                        self._emit_followup(False)
                        self._emit_state("idle")
                else:
                    self._emit_transcript(self.cfg.assistant_name)
                    self._emit_state("listening")
                    allow_followup = False
                    with self.ducker.ducked():
                        play_chime()
                        cmd = self._listen_once(timeout_s=6.0)
                        if cmd:
                            allow_followup = self._handle_command(cmd)
                    if cmd and allow_followup:
                        follow_up_until = time.monotonic() + self.cfg.follow_up_window_s
                        self._emit_followup(True)
                    else:
                        follow_up_until = 0.0
                        self._emit_followup(False)
                        self._emit_state("idle")
        finally:
            self.ducker.restore(force=True)
            self.mic.stop()
            try:
                keyboard.unhook_all_hotkeys()
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        self.ducker.restore(force=True)
        self.mic.stop()


def _run_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Elysia Voice Assistant")
    parser.add_argument("--dry-run", action="store_true", help="Do not execute real PC actions.")
    parser.add_argument("--no-ui", action="store_true", help="Run without PySide6 overlay or tray.")
    args = parser.parse_args(argv)

    _setup_logging()
    mutex_handle = _acquire_single_instance_lock()
    if mutex_handle is None:
        log.info("Another Elysia instance is already running; exiting duplicate instance.")
        return 0

    try:
        return _run_app(args)
    finally:
        _release_single_instance_lock(mutex_handle)


def _run_app(args: argparse.Namespace) -> int:
    cfg = load_config()
    log.info("Starting Elysia (dry_run=%s, no_ui=%s)", args.dry_run, args.no_ui)

    if args.no_ui:
        ctrl = AssistantController(cfg, dry_run=args.dry_run, overlay=None)
        try:
            ctrl.run()
        except KeyboardInterrupt:
            ctrl.stop()
        return 0

    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from elysia.ui.overlay import ElysiaOverlay
    from elysia.ui.tray import ElysiaTray

    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)

    overlay = ElysiaOverlay(cfg.ui)

    class UiBridge(QObject):
        request = Signal(object)
        yield_changed = Signal(object)

        def __init__(self) -> None:
            super().__init__()
            self.request.connect(self._run)

        def _run(self, fut: Future) -> None:
            try:
                fut.set_result(system.take_screenshot())
            except Exception as exc:
                fut.set_result(f"Screenshot failed: {exc}")

        def dispatch(self) -> str:
            fut: Future[str] = Future()
            self.request.emit(fut)
            return fut.result(timeout=5.0)

    bridge = UiBridge()
    system.set_screenshot_dispatcher(bridge.dispatch)

    ctrl = AssistantController(
        cfg,
        dry_run=args.dry_run,
        overlay=overlay,
        on_yield_changed=lambda apps_list: bridge.yield_changed.emit(apps_list),
    )

    def on_rescan_apps() -> None:
        threading.Thread(target=apps.rescan_apps, daemon=True).start()

    def on_sync_spotify() -> None:
        def _sync() -> None:
            msg = spotify.sync_library(cfg.spotify)
            overlay.transcript_changed.emit("Spotify Sync")
            overlay.response_changed.emit(msg)
            overlay.state_changed.emit("idle")

        threading.Thread(target=_sync, daemon=True).start()

    def on_quit() -> None:
        ctrl.stop()
        tray.hide()
        qt_app.quit()

    tray = ElysiaTray(
        on_toggle_pause=ctrl.toggle_pause,
        on_show_popup=overlay.show_test_card,
        on_rescan_apps=on_rescan_apps,
        on_sync_spotify=on_sync_spotify,
        on_quit=on_quit,
    )
    bridge.yield_changed.connect(
        lambda apps_list: tray.setToolTip(
            f"Elysia (mic yielded to {', '.join(apps_list)})"
            if apps_list
            else "Elysia Voice Assistant"
        )
    )
    tray.show()

    worker = threading.Thread(target=ctrl.run, daemon=True, name="elysia-worker")
    worker.start()

    exit_code = qt_app.exec()
    ctrl.stop()
    return exit_code


def main(argv: list[str] | None = None) -> int:
    try:
        return _run_main(argv)
    except Exception:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        crash_path = DATA_DIR / "elysia_crash.log"
        crash_path.write_text(traceback.format_exc(), encoding="utf-8")
        log.exception("Unhandled exception in Elysia main()")
        return 1


if __name__ == "__main__":
    sys.exit(main())
