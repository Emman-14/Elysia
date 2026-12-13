from elysia.brain.router import route_fast


def test_router_open_close_play():
    assert route_fast("open Steam") == ("open_app", {"name": "Steam"})
    assert route_fast("launch Notepad") == ("open_app", {"name": "Notepad"})
    assert route_fast("close Chrome") == ("close_app", {"name": "Chrome"})
    assert route_fast("play Blinding Lights on Spotify") == (
        "play_music",
        {"query": "Blinding Lights", "kind": "track"},
    )
    assert route_fast("play Numb") == ("play_music", {"query": "Numb", "kind": "track"})
    assert route_fast("Play the song Bank on It") == (
        "play_music",
        {"query": "Bank on It", "kind": "track"},
    )
    assert route_fast("play the album After Hours on Spotify") == (
        "play_music",
        {"query": "After Hours", "kind": "album"},
    )
    assert route_fast("play playlist Chill Vibes") == (
        "play_music",
        {"query": "Chill Vibes", "kind": "playlist"},
    )
    assert route_fast("Heaven Baby on Spotify") == (
        "play_music",
        {"query": "Heaven Baby", "kind": "track"},
    )


def test_router_media_controls():
    assert route_fast("pause") == ("media_control", {"action": "pause"})
    assert route_fast("resume") == ("media_control", {"action": "resume"})
    assert route_fast("stop") == ("media_control", {"action": "stop"})
    assert route_fast("next") == ("media_control", {"action": "next"})
    assert route_fast("skip") == ("media_control", {"action": "next"})
    assert route_fast("previous") == ("media_control", {"action": "previous"})


def test_router_volume_and_mute():
    assert route_fast("volume up") == ("change_volume", {"delta": 10})
    assert route_fast("volume down") == ("change_volume", {"delta": -10})
    assert route_fast("mute") == ("mute", {"on": True})
    assert route_fast("unmute") == ("mute", {"on": False})
    assert route_fast("set volume to 45") == ("set_volume", {"level": 45})
    assert route_fast("set volume to 80%") == ("set_volume", {"level": 80})


def test_router_time_and_lock():
    assert route_fast("what time is it") == ("get_time", {})
    assert route_fast("what's the date") == ("get_time", {})
    assert route_fast("lock the pc") == ("lock_pc", {})


def test_router_llm_fallback():
    assert route_fast("tell me a joke about cats") is None
    assert route_fast("what is the weather in Tokyo") is None
