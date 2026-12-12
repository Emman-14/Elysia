from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
MODELS_DIR = PROJECT_ROOT / "models"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"


@dataclass
class STTConfig:
    model_gpu: str = "small.en"
    model_cpu: str = "base.en"
    device: str = "auto"
    language: str = "en"


@dataclass
class LLMConfig:
    host: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5:7b"
    temperature: float = 0.3
    num_ctx: int = 4096
    keep_alive: str = "30m"


@dataclass
class TTSConfig:
    voice: str = "af_heart"
    speed: float = 1.0
    model_path: str = "models/kokoro-v1.0.onnx"
    voices_path: str = "models/voices-v1.0.bin"


@dataclass
class SpotifyConfig:
    client_id: str = ""
    redirect_uri: str = "http://127.0.0.1:8888/callback"
    library_refresh_hours: int = 6


@dataclass
class UIConfig:
    corner: str = "bottom-right"
    margin: int = 24
    auto_hide_s: int = 4
    width: int = 330
    height: int = 116


@dataclass
class ElysiaConfig:
    assistant_name: str = "Elysia"
    wake_words: list[str] = field(default_factory=lambda: ["elysia", "hey elysia"])
    wake_variants: list[str] = field(
        default_factory=lambda: [
            "elysia",
            "alicia",
            "elisia",
            "elysa",
            "elisa",
            "elicia",
            "alisha",
            "a lisa",
            "eli see ya",
            "ilysia",
        ]
    )
    wake_threshold: int = 80
    hotkey: str = "ctrl+alt+e"
    follow_up_window_s: int = 6
    duck_volume_factor: float = 0.15
    enable_aec: bool = True
    yield_mic_to_other_apps: bool = True
    stt: STTConfig = field(default_factory=STTConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    weather_city: str = ""
    spotify: SpotifyConfig = field(default_factory=SpotifyConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    confirm_dangerous: bool = True

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (PROJECT_ROOT / p)


def _clamp(val: int | float, low: int | float, high: int | float) -> int | float:
    return max(low, min(high, val))


def _merge_dataclass(cls: type, data: dict[str, Any] | None) -> Any:
    if not data:
        return cls()
    valid = {f for f in cls.__dataclass_fields__}
    filtered = {k: v for k, v in data.items() if k in valid}
    return cls(**filtered)


def load_config(path: Path | str | None = None) -> ElysiaConfig:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        return ElysiaConfig()

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    llm_cfg = _merge_dataclass(LLMConfig, raw.get("llm"))
    llm_cfg.temperature = float(_clamp(float(llm_cfg.temperature), 0.0, 2.0))
    llm_cfg.num_ctx = int(_clamp(int(llm_cfg.num_ctx), 512, 32768))

    tts_cfg = _merge_dataclass(TTSConfig, raw.get("tts"))
    tts_cfg.speed = float(_clamp(float(tts_cfg.speed), 0.5, 2.0))

    ui_cfg = _merge_dataclass(UIConfig, raw.get("ui"))
    ui_cfg.width = int(_clamp(int(ui_cfg.width), 240, 800))
    ui_cfg.height = int(_clamp(int(ui_cfg.height), 90, 400))
    ui_cfg.margin = int(_clamp(int(ui_cfg.margin), 0, 200))
    ui_cfg.auto_hide_s = int(_clamp(int(ui_cfg.auto_hide_s), 0, 60))

    return ElysiaConfig(
        assistant_name=str(raw.get("assistant_name", "Elysia")),
        wake_words=list(raw.get("wake_words", ["elysia", "hey elysia"])),
        wake_variants=list(raw.get("wake_variants", ElysiaConfig().wake_variants)),
        wake_threshold=int(_clamp(int(raw.get("wake_threshold", 80)), 0, 100)),
        hotkey=str(raw.get("hotkey", "ctrl+alt+e")),
        follow_up_window_s=int(_clamp(int(raw.get("follow_up_window_s", 6)), 0, 60)),
        duck_volume_factor=float(_clamp(float(raw.get("duck_volume_factor", 0.15)), 0.05, 1.0)),
        enable_aec=bool(raw.get("enable_aec", True)),
        yield_mic_to_other_apps=bool(raw.get("yield_mic_to_other_apps", True)),
        stt=_merge_dataclass(STTConfig, raw.get("stt")),
        llm=llm_cfg,
        tts=tts_cfg,
        weather_city=str(raw.get("weather_city", "")),
        spotify=_merge_dataclass(SpotifyConfig, raw.get("spotify")),
        ui=ui_cfg,
        confirm_dangerous=bool(raw.get("confirm_dangerous", True)),
    )
