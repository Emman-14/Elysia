from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path

from elysia import net
from elysia.audio.mic import list_input_devices
from elysia.audio.stt import SpeechRecognizer
from elysia.audio.tts import create_tts_from_config
from elysia.audio.wake import match_wake
from elysia.brain.llm import LLMBrain
from elysia.brain.tools import ToolRegistry
from elysia.config import load_config
from elysia.skills import apps

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("selftest")


def main() -> int:
    cfg = load_config()
    failures: list[str] = []

    print("=== 1. Speech-to-Text (faster-whisper) ===")
    stt = SpeechRecognizer(cfg.stt)
    print(f"Whisper device: {stt.device_used} ({stt.compute_type_used})")

    print("\n=== 2. Kokoro TTS -> WAV -> Whisper -> Wake Word ===")
    tts = create_tts_from_config(cfg)
    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "wake_test.wav"
        # espeak-ng phonemizes "Elysia" as "Elijah", whereas "Alicia" matches human pronunciation without STT hotword bias
        tts.synthesize_to_wav("Alicia, what time is it", wav_path)
        transcript = stt.transcribe(str(wav_path))
        matched, remainder = match_wake(transcript, cfg.wake_variants, cfg.wake_threshold)
        print(f"Transcript: {transcript!r}")
        print(f"match_wake -> matched={matched}, remainder={remainder!r}")
        if not matched or "time" not in remainder.lower():
            failures.append(f"Wake/STT check failed: transcript={transcript!r}, matched={matched}, remainder={remainder!r}")

    print("\n=== 3. Ollama LLM Tool Calling (dry-run) ===")
    registry = ToolRegistry(cfg, dry_run=True)
    brain = LLMBrain(cfg.llm, registry)
    if not brain.is_reachable():
        failures.append(f"Ollama not reachable at {cfg.llm.host}")
    else:
        brain.warm_up()
        executed: list[tuple[str, dict]] = []
        orig_execute = registry.execute

        def spy_execute(name, args=None, confirm_fn=None):
            executed.append((name, dict(args or {})))
            return orig_execute(name, args=args, confirm_fn=confirm_fn)

        registry.execute = spy_execute  # type: ignore[method-assign]

        r1 = brain.ask("set the volume to 30 percent")
        print(f"Prompt 1 reply: {r1!r}")
        brain.history.clear()
        r2 = brain.ask("open notepad")
        print(f"Prompt 2 reply: {r2!r}")
        print(f"Tool calls observed: {executed}")

        has_vol = any(name == "set_volume" and int(args.get("level", -1)) == 30 for name, args in executed)
        has_notepad = any(
            name == "open_app" and "notepad" in str(args.get("name", "")).lower()
            for name, args in executed
        )
        if not has_vol:
            failures.append(f"Expected LLM tool call set_volume(30), got {executed}")
        if not has_notepad:
            failures.append(f"Expected LLM tool call open_app('notepad'), got {executed}")

    print("\n=== 4. Input Audio Devices ===")
    devices = list_input_devices()
    print(f"Found {len(devices)} input device(s):")
    for dev in devices:
        print(f"  [{dev['index']}] {dev['name']} ({dev['channels']} ch)")

    print("\n=== 5. App Index ===")
    counts = apps.rescan_apps()
    print(f"App index counts: total={counts['total']}, start={counts['start']}, steam={counts['steam']}, epic={counts['epic']}")

    print("\n=== 6. Network Status ===")
    online = net.is_online(force=True)
    print(f"net.is_online(): {online}")

    if failures:
        print("\nSELFTEST FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("\nSELFTEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
