# Elysia — Local Voice Assistant for Windows

Elysia is an offline-first, Siri-style desktop voice assistant built for Windows. She listens in the background for the wake word **"Elysia"** (or **"Hey Elysia"**), slides up as a compact translucent glass card in the bottom-right corner without stealing focus, routes instant commands locally, reasons with a local Ollama LLM (`qwen2.5:7b`) for general requests and tool calls, and replies in a natural local female voice (Kokoro `af_heart`).

## Features

- **Always-on wake word & hotkey**: Say *"Elysia..."* or press `Ctrl+Alt+E`, with a 6-second follow-up window after each reply.
- **Local speech & voice**: `faster-whisper` (CUDA `float16` on RTX GPUs with automatic CPU `int8` fallback) + `kokoro-onnx` (`af_heart`).
- **Local brain**: Fast regex router for zero-LLM commands + Ollama (`qwen2.5:7b`) tool calling across 25 PC tools.
- **Device & game control**: Launch/close desktop apps, Microsoft Store/Xbox apps, Steam games, and Epic Games titles; volume/mute/media keys; brightness; lock/sleep/shutdown/restart/sign-out (with voice confirmation); timers/reminders; file search; screenshots; weather & web search.
- **Online & offline Spotify**:
  - **Online**: Plays requested tracks via Spotify Web API (`spotipy`), or searches and invokes playback automatically in the Spotify desktop app when no API Client ID is configured.
  - **Offline**: Searches your synced library cache (`data/spotify_library.json`), opens the album in the Spotify desktop app, and starts playback via Windows UI Automation.

## Documentation

| Document | Contents |
| :--- | :--- |
| [docs/PLAN.md](docs/PLAN.md) | Product vision, hybrid process model, reused engines, and roadmap |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | INVEST user stories, Given–When–Then acceptance criteria, and NFR targets |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | MVC/layered separation, UML class diagram, sequence diagram, and state machine |
| [docs/WORKFLOW.md](docs/WORKFLOW.md) | Branching, commit conventions, secrets policy, and Definition of Done |

## Project Layout

```text
elysia/
├── config.yaml               # Local runtime settings (copy from config.example.yaml)
├── config.example.yaml       # Shareable clean configuration template
├── requirements.txt          # Full runtime dependencies
├── requirements-test.txt     # Minimal CI / unit-test dependencies
├── run.bat / run_hidden.vbs  # Console and silent windowless launchers
├── scripts/download_models.py
├── elysia/
│   ├── audio/                # Mic capture, VAD, Whisper STT, wake matcher, chime, Kokoro TTS
│   ├── brain/                # Prompts, tool registry, fast-path router, Ollama client
│   ├── skills/               # Apps, media, system, Spotify, web, timers, files
│   ├── ui/                   # Non-activating bottom-right glass overlay, orb, system tray
│   ├── config.py             # Validated config loader
│   ├── net.py                # Cached connectivity probe
│   ├── main.py               # Controller & worker loop
│   └── selftest.py           # End-to-end local verification script
├── docs/                     # Product plan, requirements, architecture, workflow
└── tests/                    # Automated unit tests (no network or audio hardware required)
```

## Quick Start

1. Create the virtual environment, install dependencies, install Ollama + `qwen2.5:7b`, and download Kokoro voice models:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
   ollama pull qwen2.5:7b
   .\.venv\Scripts\python.exe scripts\download_models.py
   ```

2. Run automated tests and self-test:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q tests
   .\.venv\Scripts\python.exe -m elysia.selftest
   ```

3. Launch Elysia:
   - Double-click `run_hidden.vbs` for silent background mode (or `run.bat` for console logs).
   - Right-click the gradient orb icon in the Windows system tray to pause listening, preview the popup, rescan apps, sync Spotify, edit config, or toggle **Start with Windows**.

## Spotify API Setup (Optional, Recommended)

1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and create an app.
2. Add the Redirect URI: `http://127.0.0.1:8888/callback` and check **Web API**.
3. Copy the **Client ID** into `config.yaml` under `spotify.client_id` (see [config.example.yaml](config.example.yaml)).
4. Play a song or click **Tray → Sync Spotify library** once while online so offline playback has your local library cache.

> **Notes:**
> - Offline Spotify playback only works for songs downloaded in the Spotify desktop app (requires Spotify Premium).
> - Windows exclusive-fullscreen games suppress desktop overlays; use **Borderless Windowed** mode if you want Elysia visible over games.
> - Runtime logs are written to `data/elysia.log` (and uncaught `pythonw` crashes to `data/elysia_crash.log`).
