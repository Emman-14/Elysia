import numpy as np

from elysia.audio.aec import EchoCanceller


def test_aec_passthrough_when_speakers_silent():
    aec = EchoCanceller()
    mic = np.arange(480, dtype=np.int16)
    ref = np.zeros(480, dtype=np.int16)
    out = aec.process(mic, ref, ref_rms=0.0)
    assert np.array_equal(out, mic)


def test_aec_reduces_speaker_echo_when_available():
    aec = EchoCanceller()
    t = np.linspace(0.0, 0.03, 480, endpoint=False)
    speaker = (8000.0 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.int16)
    # Simulate speaker echo picked up by the mic across multiple frames so adaptive filter converges
    last_out = speaker
    for _ in range(25):
        mic_echo = (speaker.astype(np.float32) * 0.6).astype(np.int16)
        last_out = aec.process(mic_echo, speaker, ref_rms=0.2)

    assert len(last_out) == 480
    assert last_out.dtype == np.int16
    if aec.is_available:
        in_energy = float(np.mean((speaker.astype(np.float32) * 0.6) ** 2))
        out_energy = float(np.mean(last_out.astype(np.float32) ** 2))
        assert out_energy < in_energy
