from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
import logging
from typing import Any, Callable

from elysia.config import ElysiaConfig
from elysia.skills import apps, files, media, spotify, system, timers, web

log = logging.getLogger(__name__)

_CONFIRM_WORDS = ("yes", "yeah", "yep", "sure", "do it", "go ahead", "confirm", "okay", "ok")
_SKILL_TIMEOUT_S = 20.0


@dataclass
class ToolSpec:
    name: str
    fn: Callable[..., str]
    schema: dict[str, Any]
    dangerous: bool = False


def _ollama_tool(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
            },
        },
    }


class ToolRegistry:
    """Maps tool names to callables, Ollama JSON schemas, and safety/dry-run policies."""

    def __init__(self, cfg: ElysiaConfig, dry_run: bool = False, activity_log=None) -> None:
        self.cfg = cfg
        self.dry_run = dry_run
        self.activity_log = activity_log
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="elysia-skill")
        self.tools: dict[str, ToolSpec] = {}
        self._register_all()

    def _register(self, name: str, fn: Callable[..., str], schema: dict[str, Any], dangerous: bool = False) -> None:
        self.tools[name] = ToolSpec(name=name, fn=fn, schema=schema, dangerous=dangerous)

    def _register_all(self) -> None:
        self._register(
            "open_app",
            lambda name: apps.open_app(name),
            _ollama_tool(
                "open_app",
                "Open an application or game installed on the PC (including Steam, Epic, and Store apps).",
                {"name": {"type": "string", "description": "App or game name, e.g. Notepad, Steam, Counter-Strike 2."}},
                ["name"],
            ),
        )
        self._register(
            "close_app",
            lambda name: apps.close_app(name),
            _ollama_tool(
                "close_app",
                "Close a running application by name.",
                {"name": {"type": "string", "description": "Name of the running application to close."}},
                ["name"],
            ),
        )
        self._register(
            "list_running_apps",
            lambda: apps.list_running_apps(),
            _ollama_tool("list_running_apps", "List currently open user applications.", {}),
        )
        self._register(
            "play_music",
            lambda query, kind="track": spotify.play_music(query, kind=kind, cfg=self.cfg.spotify),
            _ollama_tool(
                "play_music",
                "Play a song, album, playlist, or artist on Spotify (online search or offline downloaded library).",
                {
                    "query": {"type": "string", "description": "Song, album, playlist, or artist to play."},
                    "kind": {
                        "type": "string",
                        "enum": ["track", "album", "playlist", "artist"],
                        "description": "Type of music item to search and play.",
                    },
                },
                ["query"],
            ),
        )
        self._register(
            "media_control",
            lambda action: media.media_control(action),
            _ollama_tool(
                "media_control",
                "Control active media playback.",
                {
                    "action": {
                        "type": "string",
                        "enum": ["play", "pause", "toggle", "next", "previous", "stop"],
                        "description": "Playback action to perform.",
                    }
                },
                ["action"],
            ),
        )
        self._register(
            "set_volume",
            lambda level: media.set_volume(int(level)),
            _ollama_tool(
                "set_volume",
                "Set system speaker volume to a percentage from 0 to 100.",
                {"level": {"type": "integer", "description": "Target volume percentage (0-100)."}},
                ["level"],
            ),
        )
        self._register(
            "change_volume",
            lambda delta: media.change_volume(int(delta)),
            _ollama_tool(
                "change_volume",
                "Adjust system volume up or down by a relative percentage delta (e.g. 10 or -10).",
                {"delta": {"type": "integer", "description": "Volume change amount, positive or negative."}},
                ["delta"],
            ),
        )
        self._register(
            "mute",
            lambda on=True: media.mute(bool(on)),
            _ollama_tool(
                "mute",
                "Mute or unmute system audio.",
                {"on": {"type": "boolean", "description": "True to mute, False to unmute."}},
                ["on"],
            ),
        )
        self._register(
            "set_brightness",
            lambda level: system.set_brightness(int(level)),
            _ollama_tool(
                "set_brightness",
                "Set screen brightness percentage from 0 to 100.",
                {"level": {"type": "integer", "description": "Target brightness percentage (0-100)."}},
                ["level"],
            ),
        )
        self._register(
            "lock_pc",
            lambda: system.lock_pc(),
            _ollama_tool("lock_pc", "Lock the Windows workstation.", {}),
        )
        self._register(
            "sleep_pc",
            lambda: system.sleep_pc(),
            _ollama_tool("sleep_pc", "Put the Windows PC to sleep.", {}),
            dangerous=True,
        )
        self._register(
            "shutdown_pc",
            lambda: system.shutdown_pc(),
            _ollama_tool("shutdown_pc", "Shut down the Windows PC.", {}),
            dangerous=True,
        )
        self._register(
            "restart_pc",
            lambda: system.restart_pc(),
            _ollama_tool("restart_pc", "Restart the Windows PC.", {}),
            dangerous=True,
        )
        self._register(
            "sign_out",
            lambda: system.sign_out(),
            _ollama_tool("sign_out", "Sign out of the current Windows session.", {}),
            dangerous=True,
        )
        self._register(
            "open_website",
            lambda url: web.open_website(url),
            _ollama_tool(
                "open_website",
                "Open a website URL in the default browser.",
                {"url": {"type": "string", "description": "Website name or URL."}},
                ["url"],
            ),
        )
        self._register(
            "web_search",
            lambda query: web.web_search(query),
            _ollama_tool(
                "web_search",
                "Search the web on Google in the browser.",
                {"query": {"type": "string", "description": "Search query."}},
                ["query"],
            ),
        )
        self._register(
            "get_weather",
            lambda city=None: web.get_weather(city=city, default_city=self.cfg.weather_city),
            _ollama_tool(
                "get_weather",
                "Get the current weather for a city or the user's current location.",
                {"city": {"type": "string", "description": "Optional city name."}},
            ),
        )
        self._register(
            "get_time",
            lambda: web.get_time(),
            _ollama_tool("get_time", "Get the current local time and date.", {}),
        )
        self._register(
            "set_timer",
            lambda seconds, label="timer": timers.set_timer(int(seconds), label=label),
            _ollama_tool(
                "set_timer",
                "Set a countdown timer for a number of seconds.",
                {
                    "seconds": {"type": "integer", "description": "Duration in seconds."},
                    "label": {"type": "string", "description": "Optional timer label."},
                },
                ["seconds"],
            ),
        )
        self._register(
            "set_reminder",
            lambda minutes, text: timers.set_reminder(float(minutes), text=text),
            _ollama_tool(
                "set_reminder",
                "Set a reminder after a number of minutes.",
                {
                    "minutes": {"type": "number", "description": "Minutes until the reminder fires."},
                    "text": {"type": "string", "description": "What to remind the user about."},
                },
                ["minutes", "text"],
            ),
        )
        self._register(
            "cancel_timers",
            lambda: timers.cancel_timers(),
            _ollama_tool("cancel_timers", "Cancel all active timers and reminders.", {}),
        )
        self._register(
            "find_file",
            lambda name: files.find_file(name),
            _ollama_tool(
                "find_file",
                "Search user folders for a file by name and open it.",
                {"name": {"type": "string", "description": "File name or partial name."}},
                ["name"],
            ),
        )
        self._register(
            "open_folder",
            lambda name: files.open_folder(name),
            _ollama_tool(
                "open_folder",
                "Open a user folder (downloads, documents, desktop, pictures, music, videos) or explicit path.",
                {"name": {"type": "string", "description": "Folder name or path."}},
                ["name"],
            ),
        )
        self._register(
            "take_screenshot",
            lambda: system.take_screenshot(),
            _ollama_tool("take_screenshot", "Take a screenshot of the primary screen.", {}),
        )
        self._register(
            "show_desktop",
            lambda: system.show_desktop(),
            _ollama_tool("show_desktop", "Minimize windows to show the Windows desktop.", {}),
        )

    def schemas(self) -> list[dict[str, Any]]:
        return [spec.schema for spec in self.tools.values()]

    def execute(
        self,
        name: str,
        args: dict[str, Any] | None = None,
        confirm_fn: Callable[[str], str | None] | None = None,
    ) -> str:
        spec = self.tools.get(name)
        if spec is None:
            return f"Unknown tool: {name}."

        clean_args = dict(args or {})

        if self.dry_run:
            arg_parts = ", ".join(f"{k}={v!r}" for k, v in clean_args.items())
            return f"DRY: {name}({arg_parts})"

        if spec.dangerous and self.cfg.confirm_dangerous:
            if confirm_fn is None:
                return f"Cancelled {name} because confirmation wasn't available."
            reply = (confirm_fn("Are you sure?") or "").lower()
            if not any(word in reply for word in _CONFIRM_WORDS):
                return "Cancelled."

        future = self._executor.submit(spec.fn, **clean_args)
        try:
            result = str(future.result(timeout=_SKILL_TIMEOUT_S))
            if self.activity_log is not None:
                self.activity_log.record_tool(name, clean_args)
            return result
        except FutureTimeoutError:
            log.error("Tool %s timed out after %.1fs", name, _SKILL_TIMEOUT_S)
            return f"Sorry, {name} took too long and timed out."
        except TypeError as exc:
            log.warning("Invalid arguments for %s(%s): %s", name, clean_args, exc)
            return f"I couldn't run {name} with those arguments."
        except Exception as exc:
            log.exception("Tool %s raised an error", name)
            return f"Something went wrong running {name}: {exc}"
