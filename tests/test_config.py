from elysia.config import ElysiaConfig, load_config


def test_load_config_defaults_when_missing(tmp_path):
    cfg = load_config(tmp_path / "does_not_exist.yaml")
    assert isinstance(cfg, ElysiaConfig)
    assert cfg.assistant_name == "Elysia"
    assert cfg.wake_threshold == 85
    assert cfg.duck_volume_factor == 0.15
    assert cfg.ui.width == 330
    assert cfg.ui.height == 116


def test_load_config_valid_values(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        """
assistant_name: Elysia
wake_threshold: 85
follow_up_window_s: 8
llm:
  temperature: 0.4
  num_ctx: 8192
tts:
  speed: 1.1
ui:
  width: 360
  height: 130
  margin: 16
  auto_hide_s: 5
""",
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.wake_threshold == 85
    assert cfg.follow_up_window_s == 8
    assert cfg.llm.temperature == 0.4
    assert cfg.llm.num_ctx == 8192
    assert cfg.tts.speed == 1.1
    assert cfg.ui.width == 360
    assert cfg.ui.height == 130
    assert cfg.ui.margin == 16
    assert cfg.ui.auto_hide_s == 5


def test_load_config_clamps_out_of_range_values(tmp_path):
    cfg_file = tmp_path / "bad_config.yaml"
    cfg_file.write_text(
        """
wake_threshold: 250
follow_up_window_s: -3
duck_volume_factor: -0.5
llm:
  temperature: 9.0
  num_ctx: 100
tts:
  speed: 5.0
ui:
  width: 50
  height: 10
  margin: -10
  auto_hide_s: 999
""",
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.wake_threshold == 100
    assert cfg.follow_up_window_s == 0
    assert cfg.duck_volume_factor == 0.0
    assert cfg.llm.temperature == 2.0
    assert cfg.llm.num_ctx == 512
    assert cfg.tts.speed == 2.0
    assert cfg.ui.width == 240
    assert cfg.ui.height == 90
    assert cfg.ui.margin == 0
    assert cfg.ui.auto_hide_s == 60
