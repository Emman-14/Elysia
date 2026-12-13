from types import SimpleNamespace

from elysia.audio.stt_filter import filter_transcript_segments


def test_active_listening_keeps_short_low_logprob_command():
    segs = [SimpleNamespace(text=" Open Spotify ", no_speech_prob=0.1, avg_logprob=-1.15)]
    assert filter_transcript_segments(segs, strict=False) == "Open Spotify"


def test_active_listening_drops_high_no_speech_prob():
    segs = [SimpleNamespace(text="hallucination", no_speech_prob=0.85, avg_logprob=-0.5)]
    assert filter_transcript_segments(segs, strict=False) == ""


def test_strict_idle_keeps_valid_wake_utterance():
    segs = [SimpleNamespace(text=" Elysia ", no_speech_prob=0.1, avg_logprob=-1.05)]
    assert filter_transcript_segments(segs, strict=True) == "Elysia"


def test_strict_idle_drops_high_no_speech_and_low_confidence_noise():
    segs = [
        SimpleNamespace(text="Elysia", no_speech_prob=0.70, avg_logprob=-0.4),
        SimpleNamespace(text="you", no_speech_prob=0.45, avg_logprob=-1.30),
    ]
    assert filter_transcript_segments(segs, strict=True) == ""
