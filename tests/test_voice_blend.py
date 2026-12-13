import numpy as np
import pytest

from elysia.audio.voice_blend import parse_voice_spec, resolve_voice_style


def test_single_voice_returns_name_without_loading_style():
    called = False

    def get_style(_name: str) -> np.ndarray:
        nonlocal called
        called = True
        return np.zeros((510, 1, 256), dtype=np.float32)

    assert resolve_voice_style("af_bella", get_style) == "af_bella"
    assert called is False


def test_weighted_blend_computes_exact_weighted_sum():
    styles = {
        "af_bella": np.ones((510, 1, 256), dtype=np.float32) * 2.0,
        "af_nova": np.ones((510, 1, 256), dtype=np.float32) * 4.0,
    }
    out = resolve_voice_style("af_bella:0.65+af_nova:0.35", styles.__getitem__)
    assert isinstance(out, np.ndarray)
    assert out.dtype == np.float32
    assert out.shape == (510, 1, 256)
    expected = np.float32(0.65 * 2.0 + 0.35 * 4.0)
    assert np.allclose(out, expected)


def test_unweighted_blend_averages_components():
    styles = {
        "af_bella": np.zeros((4, 1, 8), dtype=np.float32),
        "af_nova": np.ones((4, 1, 8), dtype=np.float32) * 10.0,
    }
    out = resolve_voice_style("af_bella+af_nova", styles.__getitem__)
    assert isinstance(out, np.ndarray)
    assert np.allclose(out, 5.0)


@pytest.mark.parametrize(
    "bad_spec",
    [
        "",
        "   ",
        "af_bella:0",
        "af_bella:-1",
        ":0.5",
        "af_bella+ ",
        "af_bella:abc+af_nova:0.5",
    ],
)
def test_invalid_voice_specs_raise_value_error(bad_spec: str):
    with pytest.raises(ValueError):
        parse_voice_spec(bad_spec)
