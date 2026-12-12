# Elysia — Requirements Specification

## 1. User Stories & Acceptance Criteria

All stories follow the **INVEST** principles (Independent, Negotiable, Valuable, Estimable, Small, Testable) and define verifiable **Given–When–Then** acceptance criteria.

---

### US-01: Wake-Word & Same-Breath Activation
> **As a** desktop user, **I want** to say *"Elysia"* followed by a command in one sentence (or pause for a chime) **so that** I can interact hands-free at my own pace.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Elysia is in `IDLE` state | User says *"Elysia, open Notepad"* | Wake word matches, remainder `"open Notepad"` executes immediately |
| 2 | Elysia is in `IDLE` state | User says *"Hey Alicia, what time is it"* (phonetic STT variant) | Fuzzy wake matcher accepts the variant and routes `"what time is it"` |
| 3 | Elysia is in `IDLE` state | User says *"Elysia"* alone | Chime plays, overlay shows `Listening…`, and next utterance is captured for up to 6 s |
| 4 | Elysia is in `IDLE` state | User says *"Hello there"* | Wake matcher returns `False` and nothing is executed |

---

### US-02: Global Hotkey & Follow-Up Window
> **As a** desktop user, **I want** a manual keyboard shortcut and a brief follow-up window after each reply **so that** I can issue back-to-back commands without repeating the wake word.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Elysia is running in the background | User presses `Ctrl+Alt+E` | Chime plays and Elysia immediately enters `LISTENING` |
| 2 | Elysia just finished speaking a reply | User speaks within `follow_up_window_s` (default 6 s) | Command is processed directly without requiring the wake word |
| 3 | Follow-up window expires with no speech | 6 s elapse silently | Overlay fades out and Elysia returns to `IDLE` |

---

### US-03: Instant Fast-Path PC Commands
> **As a** desktop user, **I want** common commands like volume, media keys, time, and locking the PC to execute without waiting on the LLM **so that** responses feel instantaneous.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Audio is playing | User says *"set volume to 40"* or *"mute"* | `route_fast` matches directly and updates system endpoint volume |
| 2 | Media is active | User says *"pause"*, *"skip"*, or *"previous"* | Virtual media key executes without an Ollama request |
| 3 | User is stepping away | User says *"lock the PC"* | `LockWorkStation()` runs immediately |

---

### US-04: Natural-Language Tool Calling via Local LLM
> **As a** desktop user, **I want** open-ended requests and multi-step queries handled by a local LLM with tool access **so that** I can speak naturally offline.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Ollama is running locally | User asks *"set brightness to 70 and tell me the weather"* | LLM invokes registered tools and speaks a concise 1–2 sentence reply |
| 2 | Ollama service is stopped | User asks a general question | Elysia catches the connection error and speaks *"My brain isn't running — please start Ollama."* |

---

### US-05: App & Game Discovery and Launch
> **As a** PC gamer and multitasker, **I want** Elysia to launch and close desktop apps, Microsoft Store apps, Steam games, and Epic Games titles by spoken name **so that** I don't need to hunt through launchers.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | App index is populated | User says *"open Counter Strike"* | Fuzzy matcher finds `"Counter-Strike 2"` and launches `steam://rungameid/...` |
| 2 | User wants to close an app | User says *"close Chrome"* | Matching non-protected user process is terminated cleanly |
| 3 | Requested app is unknown | User says *"open NonExistentApp"* | Elysia replies *"I couldn't find an app called NonExistentApp."* |

---

### US-06: Online Spotify Search & Playback
> **As a** Spotify listener online, **I want** Elysia to search for a requested song and start playing it automatically **so that** I don't have to click Play manually.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Online with `spotify.client_id` configured | User says *"play Blinding Lights"* | Spotipy searches Spotify and calls `start_playback` with album context and track offset |
| 2 | Online without `client_id` configured | User says *"play the song Bank on It"* | Query cleans to `"Bank on It"`, Spotify desktop opens search, and UIA invokes `Play Bank On It` inside `Search results` |

---

### US-07: Offline Spotify Playback from Library Cache
> **As a** Spotify listener without internet, **I want** Elysia to look up my downloaded songs locally and play them from their album in the Spotify desktop app **so that** music control still works offline.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | Offline with synced `data/spotify_library.json` | User asks for a cached song | Fuzzy lookup finds the track, opens `album_uri`, and plays the track via UIA |
| 2 | Offline and song is not in cache | User asks for an uncached song | Elysia replies *"I can't find that song in your downloaded music."* |

---

### US-08: Confirmation Gate for Destructive Actions
> **As a** desktop user, **I want** Elysia to ask for verbal confirmation before sleep, shutdown, restart, or sign-out **so that** accidental misheard phrases never power off my PC.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | `confirm_dangerous: true` | User says *"shut down the PC"* | Elysia asks *"Are you sure?"* and listens once |
| 2 | Confirmation prompt active | User says *"yes"* / *"do it"* | Action executes (`shutdown /s /t 5`) |
| 3 | Confirmation prompt active | User says *"no"* or stays silent | Action is cancelled and PC remains on |

---

### US-09: Non-Activating Bottom-Right Glass Overlay
> **As a** user working or gaming in another window, **I want** a compact bottom-right popup that stays on top without stealing keyboard or mouse focus **so that** my active window is never interrupted.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | User is typing in an editor or game | Elysia wakes up | Overlay slides up at bottom-right above taskbar with `WS_EX_NOACTIVATE` and active window retains focus |
| 2 | User clicks the overlay card | Card is visible | Overlay dismisses immediately |

---

### US-10: Timers, Reminders & System Tray Management
> **As a** desktop user, **I want** spoken timers and a tray menu for pausing, rescanning apps, syncing Spotify, and startup settings **so that** I can manage the assistant effortlessly.

| # | Given | When | Then |
| :--- | :--- | :--- | :--- |
| 1 | User sets a 5-minute timer | Timer expires | Chime plays 3×, overlay displays the label, and Elysia announces completion |
| 2 | User toggles **Pause listening** in tray | Mic is paused | Incoming mic audio is ignored until resumed |

---

## 2. Non-Functional Requirements (ISO/IEC 25010)

| Quality Attribute | Requirement & Measurable Target |
| :--- | :--- |
| **Performance Efficiency** | Fast-path intents (`route_fast`) resolve in `< 100 ms` after transcription. STT runs on CUDA `float16` when available and automatically falls back to CPU `int8` if GPU initialization fails. |
| **Reliability** | Every skill executes under a `20 s` timeout so hung external APIs or UI automation cannot freeze the worker thread or Qt UI. |
| **Compatibility & Offline Operation** | Wake-word detection, STT, LLM reasoning, TTS, app launching, timers, volume, brightness, and cached Spotify playback operate with zero internet access (`net.is_online() == False`). |
| **Security & Privacy** | Audio never leaves the machine for STT or TTS. Microphone input is muted during TTS playback to prevent self-triggering. Destructive OS commands require confirmation when `confirm_dangerous` is enabled. OAuth tokens and local caches under `data/` are excluded from version control. |
| **Usability & Accessibility** | Overlay renders high-contrast white text (`rgba(255,255,255,245)`) over dark translucent glass (`rgba(18,16,28,215)`, contrast ratio `> 9:1`), includes spoken audio feedback plus visual state indicators, and supports configurable `ui.width` and `ui.height`. |
| **Maintainability** | Clear separation across `audio/`, `brain/`, `skills/`, and `ui/`. Pure logic modules (`wake.py`, `router.py`, `config.py`, `apps.py` parsers, `spotify.py` query cleaner) are covered by offline `pytest` unit tests. |
