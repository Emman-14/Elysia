from elysia.audio.wake import match_wake


def test_wake_with_command():
    matched, remainder = match_wake("Elysia open steam")
    assert matched is True
    assert remainder.lower() == "open steam"


def test_wake_variant_with_greeting():
    matched, remainder = match_wake("hey alicia, what time is it")
    assert matched is True
    assert remainder.lower() == "what time is it"


def test_non_wake_phrase():
    matched, remainder = match_wake("hello there")
    assert matched is False
    assert remainder == ""


def test_wake_alone_empty_remainder():
    matched, remainder = match_wake("elisa")
    assert matched is True
    assert remainder == ""


def test_wake_multiword_variant():
    matched, remainder = match_wake("a lisa, set volume to 50")
    assert matched is True
    assert remainder.lower() == "set volume to 50"


def test_wake_rejects_repetition_hallucination():
    matched, remainder = match_wake("Elysia Elysia Elysia Elysia Elysia")
    assert matched is False
    assert remainder == ""


def test_wake_mid_utterance_after_lyrics():
    matched, remainder = match_wake("in the front of the plane Elysia pause")
    assert matched is True
    assert remainder.lower() == "pause"

    matched2, remainder2 = match_wake("in the front of the plane hey elysia volume down")
    assert matched2 is True
    assert remainder2.lower() == "volume down"


def test_lyrics_without_wake_ignored():
    matched, remainder = match_wake("This dream understand now like the trees in the summer")
    assert matched is False
    assert remainder == ""
