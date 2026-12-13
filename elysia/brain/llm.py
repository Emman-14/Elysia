from __future__ import annotations

import json
import logging
from typing import Any, Callable

import requests

from elysia.brain.prompts import build_system_prompt
from elysia.brain.tools import ToolRegistry
from elysia.config import LLMConfig

log = logging.getLogger(__name__)

_OLLAMA_DOWN_MSG = "My brain isn't running — please start Ollama."


class LLMBrain:
    """Ollama /api/chat client with tool calling and sliding conversation history."""

    def __init__(self, cfg: LLMConfig, registry: ToolRegistry, activity_log=None) -> None:
        self.cfg = cfg
        self.registry = registry
        self.activity_log = activity_log
        self.history: list[dict[str, Any]] = []
        self._max_history_messages = 20  # last 10 user/assistant turns

    def _chat_url(self) -> str:
        return self.cfg.host.rstrip("/") + "/api/chat"

    def is_reachable(self) -> bool:
        try:
            resp = requests.get(self.cfg.host.rstrip("/") + "/api/tags", timeout=2.5)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def warm_up(self) -> bool:
        try:
            resp = requests.post(
                self._chat_url(),
                json={
                    "model": self.cfg.model,
                    "messages": [{"role": "user", "content": "hi"}],
                    "stream": False,
                    "keep_alive": self.cfg.keep_alive,
                    "options": {"num_ctx": self.cfg.num_ctx, "num_predict": 1},
                },
                timeout=120,
            )
            return resp.status_code == 200
        except requests.RequestException as exc:
            log.warning("Ollama warm-up failed: %s", exc)
            return False

    def _trim_history(self) -> None:
        if len(self.history) > self._max_history_messages:
            self.history = self.history[-self._max_history_messages :]

    def record_turn(self, user_text: str, assistant_text: str) -> None:
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": assistant_text})
        self._trim_history()

    def ask(
        self,
        user_text: str,
        confirm_fn: Callable[[str], str | None] | None = None,
    ) -> str:
        recent_activity = (
            self.activity_log.format_for_prompt(window_minutes=60)
            if self.activity_log is not None
            else None
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt(recent_activity=recent_activity)},
            *self.history,
            {"role": "user", "content": user_text},
        ]

        tool_schemas = self.registry.schemas()
        last_tool_result = ""
        called_any_tool = False

        for _round in range(4):
            try:
                resp = requests.post(
                    self._chat_url(),
                    json={
                        "model": self.cfg.model,
                        "messages": messages,
                        "tools": tool_schemas,
                        "stream": False,
                        "keep_alive": self.cfg.keep_alive,
                        "options": {
                            "temperature": self.cfg.temperature,
                            "num_ctx": self.cfg.num_ctx,
                        },
                    },
                    timeout=120,
                )
                resp.raise_for_status()
                payload = resp.json()
            except requests.RequestException as exc:
                log.warning("Ollama request failed: %s", exc)
                return _OLLAMA_DOWN_MSG
            except Exception as exc:
                log.warning("Ollama response error: %s", exc)
                return "I had trouble thinking about that."

            msg = payload.get("message") or {}
            messages.append(msg)

            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                reply = (msg.get("content") or "").strip() or last_tool_result or "Done."
                self.record_turn(user_text, reply)
                if not called_any_tool and self.activity_log is not None:
                    self.activity_log.record_chat(user_text)
                return reply

            for tc in tool_calls:
                called_any_tool = True
                fn_info = tc.get("function") or {}
                fn_name = fn_info.get("name", "")
                raw_args = fn_info.get("arguments") or {}
                if isinstance(raw_args, str):
                    try:
                        parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    except json.JSONDecodeError:
                        parsed_args = {}
                else:
                    parsed_args = dict(raw_args)

                log.info("LLM tool call: %s(%s)", fn_name, parsed_args)
                result = self.registry.execute(fn_name, parsed_args, confirm_fn=confirm_fn)
                last_tool_result = result
                messages.append({"role": "tool", "content": result})

        fallback = last_tool_result or "Done."
        self.record_turn(user_text, fallback)
        return fallback
