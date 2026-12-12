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
