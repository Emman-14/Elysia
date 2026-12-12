# Elysia — System Architecture

## 1. Architectural Separation (MVC + Modular Skills)

Elysia separates real-time audio processing, decision logic, PC integration, and UI rendering across four packages:

- **Controller (`elysia/main.py` — `AssistantController`):** Runs the background worker loop, coordinates `audio/` capture and transcription, dispatches intents through `brain/`, triggers TTS replies, and publishes state updates via thread-safe Qt signals.
- **Model / Domain & Services (`elysia/brain/` + `elysia/skills/`):** Owns all routing rules, LLM tool execution, app indexing, timers, system controls, and Spotify playback logic. No UI code lives in skills or brain modules.
- **View (`elysia/ui/` — `ElysiaOverlay`, `OrbWidget`, `ElysiaTray`):** Renders the animated orb, live transcript, response text, and tray menu purely from Qt signals and `UIConfig`.
- **Configuration & Utilities (`elysia/config.py`, `elysia/net.py`):** Validates and clamps `config.yaml` bounds at load time and caches network reachability probes (`10 s` TTL).

---

## 2. Class Diagram

```mermaid
classDiagram
    class ElysiaConfig {
        +String assistant_name
        +int wake_threshold
        +String hotkey
        +int follow_up_window_s
        +bool confirm_dangerous
        +resolve_path(raw_path) Path
    }

    class AssistantController {
        -Event _stop_event
        -bool _paused
        +toggle_pause() bool
        +trigger_hotkey() void
        +run() void
        +stop() void
    }

    class MicStream {
        +Queue frames
        +bool muted
        +start() void
        +stop() void
        +clear() void
    }

    class VADSegmenter {
        +next_segment(frame_queue, timeout_s) ndarray
    }

    class SpeechRecognizer {
        +String device_used
        +transcribe(audio) String
    }

    class TTSEngine {
        +synthesize(text) tuple
        +speak(text) void
    }

    class ToolRegistry {
        +dict tools
        +bool dry_run
        +schemas() list
        +execute(name, args, confirm_fn) String
    }

    class LLMBrain {
        +list history
        +is_reachable() bool
        +warm_up() bool
        +ask(user_text, confirm_fn) String
    }

    class AppIndex {
        +refresh() dict
        +find(query) AppEntry
    }

    class TimerManager {
        +set_timer(seconds, label) String
        +set_reminder(minutes, text) String
        +cancel_all() String
    }

    class ElysiaOverlay {
        +Signal state_changed
        +Signal transcript_changed
        +Signal response_changed
        +Signal level_changed
        +show_popup() void
    }

    class OrbWidget {
        +set_state(state) void
        +set_level(level) void
    }

    class ElysiaTray {
        +QAction pause_action
        +QAction startup_action
    }

    AssistantController --> ElysiaConfig
    AssistantController --> MicStream
    AssistantController --> VADSegmenter
    AssistantController --> SpeechRecognizer
    AssistantController --> TTSEngine
    AssistantController --> ToolRegistry
    AssistantController --> LLMBrain
    AssistantController ..> ElysiaOverlay : Qt signals
    LLMBrain --> ToolRegistry
    ToolRegistry ..> AppIndex
    ToolRegistry ..> TimerManager
    ElysiaOverlay *-- OrbWidget
    ElysiaTray ..> ElysiaOverlay : previews
```

---

## 3. End-to-End Voice Request Sequence

```mermaid
sequenceDiagram
    actor User
    participant Mic as MicStream
    participant VAD as VADSegmenter
    participant STT as SpeechRecognizer
    participant Wake as match_wake
    participant Brain as Router / LLMBrain
    participant Skill as ToolRegistry / Skill
    participant TTS as TTSEngine
    participant UI as ElysiaOverlay

    User->>Mic: Speaks "Elysia, set volume to 40"
    Mic->>VAD: 30 ms int16 frames
    VAD-->>STT: Speech utterance (float32)
    STT-->>Wake: "Elysia, set volume to 40"
    Wake-->>Brain: matched=True, remainder="set volume to 40"
    Brain->>UI: state="thinking", transcript
    alt Fast-path regex matches
        Brain->>Skill: route_fast -> set_volume(40)
    else Natural language
        Brain->>Skill: Ollama /api/chat tool_calls
    end
    Skill-->>Brain: "Volume set to 40 percent."
    Brain->>UI: state="speaking", response
    Brain->>TTS: speak("Volume set to 40 percent.")
    TTS->>Mic: muted = True
    TTS-->>User: Kokoro audio output
    TTS->>Mic: muted = False
    Brain->>UI: followup_changed(True)
```

---

## 4. Assistant Lifecycle States

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LISTENING : Wake word alone / Ctrl+Alt+E
    IDLE --> THINKING : Wake word + command
    IDLE --> PAUSED : Tray Pause listening
    PAUSED --> IDLE : Tray Resume listening
    LISTENING --> THINKING : Utterance captured
    LISTENING --> IDLE : 6 s timeout
    THINKING --> SPEAKING : Tool/LLM reply ready
    THINKING --> ERROR : Unexpected failure
    SPEAKING --> FOLLOW_UP : Reply finished
    FOLLOW_UP --> THINKING : Follow-up command spoken
    FOLLOW_UP --> IDLE : Follow-up window expires
    ERROR --> IDLE : Auto-hide timer
```
