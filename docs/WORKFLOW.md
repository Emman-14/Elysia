# Elysia — Engineering Workflow & Definition of Done

## 1. Development Board & WIP Discipline

Work is tracked in small, finishable increments using four states with a work-in-progress limit of **2 active tasks**:

| Column | Purpose |
| :--- | :--- |
| **Backlog** | Scoped features, bug fixes, or polish ideas not yet started |
| **In Progress** *(max 2)* | Active changes being implemented and tested locally |
| **Verified** | Code passes `pytest` and live checks (`selftest` or app launch) |
| **Done** | Merged to `main` and meets the Definition of Done |

---

## 2. Git Branching & Commit Conventions

- **`main` stays runnable:** Never commit broken code or half-wired changes directly onto `main`.
- **Short-lived topic branches:** Create a branch per change, merge back once verified:
  - `feature/<short-name>` — new capabilities or skills (e.g., `feature/spotify-autoplay`)
  - `fix/<short-name>` — bug fixes (e.g., `fix/pythonw-logging`)
  - `docs/<short-name>` — documentation updates
- **Clear imperative commits:** Write commit messages that state what changed and why:
  - Good: `"Clean music query prefixes and invoke Spotify search play button"`
  - Avoid: `"update"` or `"fix stuff"`

---

## 3. Secrets & Local Artifacts

- Never commit personal credentials, OAuth tokens, virtual environments, or downloaded model binaries.
- `.gitignore` excludes `.venv/`, `data/`, `models/`, `__pycache__/`, `.pytest_cache/`, `*.log`, and `config.local.yaml`.
- Use [config.example.yaml](../config.example.yaml) as the clean shareable template and keep personal keys (`spotify.client_id`, `weather_city`) only in local `config.yaml` or `config.local.yaml`.

---

## 4. Definition of Done

A change is **Done** only when all five checks pass:

1. **Behavior matches spec:** Requested feature or fix works as specified in [REQUIREMENTS.md](REQUIREMENTS.md) without breaking existing flows.
2. **Automated tests pass:** `python -m pytest -q tests` passes with zero failures or skipped assertions.
3. **Live verification:** Behavioral changes are verified via `python -m elysia.selftest` or running the desktop app cleanly with zero tracebacks in `data/elysia.log`.
4. **Docs & config in sync:** Any new setting, dependency, or behavior change is reflected in [config.example.yaml](../config.example.yaml), [README.md](../README.md), and `docs/`.
5. **Clean repository state:** `git status` shows no untracked caches, logs, tokens, or temporary files staged for commit.
