# Elysia — Product Plan & Roadmap

## 1. Product Vision & Problem Statement

Desktop users frequently switch between games, browsers, editors, and media players where reaching for the keyboard or mouse breaks flow. Cloud voice assistants handle basic queries, but they cannot manage local Windows applications, launch games across multiple stores, or play personal music libraries cleanly when offline — and they send every microphone utterance to remote servers.

**Elysia** is a local-first Windows desktop voice assistant designed for privacy, low latency, and direct PC control:

- **Private & offline-capable:** Speech recognition, natural-language reasoning, and neural voice synthesis all run locally on the user's machine.
- **Non-intrusive UI:** A compact translucent glass card pops up in the bottom-right corner over active or inactive windows without stealing focus.
- **Full device & media control:** Manages system audio, brightness, power actions, files, timers, applications, Steam/Epic games, and both online and offline Spotify playback.

---

## 2. Process Model

Elysia follows an **Incremental + Reuse-Oriented Hybrid** process model:

- **Incremental delivery:** Capabilities ship in small, independently testable vertical slices (`audio/` pipeline → fast-path router + LLM tools → skills → overlay & tray), keeping `main` continuously runnable and verifiable.
- **Reuse-oriented core:** Rather than reinventing speech, synthesis, or inference primitives, Elysia integrates proven local engines behind clean Python boundaries.

### Reused Components

| Component | Role in Elysia | Offline Support |
| :--- | :--- | :--- |
| `faster-whisper` (CTranslate2) | Local speech-to-text (CUDA `float16` with automatic CPU `int8` fallback) | Yes |
| `webrtcvad` | Frame-level voice activity segmentation (`30 ms` frames) | Yes |
| `kokoro-onnx` (`af_heart`) | Natural local female neural text-to-speech | Yes |
| Ollama (`qwen2.5:7b`) | Local LLM reasoning and JSON tool calling | Yes |
| `PySide6` + Win32 API | Non-activating, always-on-top glass overlay and system tray | Yes |
| `pycaw` / `psutil` / `pywinauto` | Windows volume, process lifecycle, and desktop UI automation | Yes |
| `spotipy` | Spotify Web API search, playback control, and library caching | Online sync; offline cache lookup |

---

## 3. Release Increments

### v0.1 — Core Voice Assistant & PC Control (Delivered)
- Continuous mic capture, VAD segmentation, CUDA/CPU Whisper STT, wake-word matching (`"Elysia"`, `"Hey Elysia"`), and Kokoro female TTS.
- Fast-path regex router and Ollama tool-calling loop across 25 PC skills (apps, games, volume, media keys, brightness, power actions with confirmation, timers, files, weather, web search).
- Translucent bottom-right glass overlay, animated 60 fps orb, system tray controls, and Windows startup toggle.

### v0.2 — Spotify Auto-Play & Compact Overlay (Delivered)
- Query normalization (`clean_music_query`) and targeted Spotify Desktop UIA playback (`_find_play_button` + `invoke()`) so spoken requests play automatically instead of stopping at search results.
- Compact `330×116` overlay layout with configurable `ui.width` and `ui.height`.
- Defensive config boundary clamping, CI test suite, and structured engineering documentation.

### v0.3+ — Planned Backlog
- Custom dedicated wake-word acoustic detector (e.g., `openWakeWord`) to reduce idle transcription overhead.
- Multi-monitor corner and screen selector from the system tray.
- Optional push-to-talk hold mode alongside toggle hotkey.
- Extended offline Spotify UIA matching for multi-disc albums and compilations.
