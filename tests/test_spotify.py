import json
from unittest.mock import MagicMock

from elysia.config import SpotifyConfig
from elysia.skills import spotify


def test_spotify_online_plays_with_album_context(monkeypatch):
    monkeypatch.setattr(spotify.net, "is_online", lambda: True)
    monkeypatch.setattr(spotify, "ensure_desktop_running", lambda: True)

    mock_sp = MagicMock()
    mock_sp.search.return_value = {
        "tracks": {
            "items": [
                {
                    "name": "Blinding Lights",
                    "uri": "spotify:track:123",
                    "artists": [{"name": "The Weeknd"}],
                    "album": {"uri": "spotify:album:999", "name": "After Hours"},
                }
            ]
        }
    }
    mock_sp.devices.return_value = {"devices": [{"id": "pc-1", "type": "Computer"}]}
    monkeypatch.setattr(spotify, "_create_spotify_client", lambda cfg: mock_sp)

    reply = spotify.play_music("Blinding Lights", cfg=SpotifyConfig(client_id="fake-id"))
    assert "Blinding Lights" in reply
    assert "The Weeknd" in reply
    mock_sp.start_playback.assert_called_once_with(
        device_id="pc-1",
        context_uri="spotify:album:999",
        offset={"uri": "spotify:track:123"},
    )


def test_spotify_offline_uses_cache_and_uia(monkeypatch, tmp_path):
    cache_file = tmp_path / "spotify_library.json"
    cache_file.write_text(
        json.dumps(
            [
                {
                    "name": "Starboy",
                    "artists": "The Weeknd",
                    "album": "Starboy",
                    "album_uri": "spotify:album:starboy123",
                    "track_uri": "spotify:track:starboy456",
                    "track_number": 1,
                }
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(spotify, "LIBRARY_CACHE_PATH", cache_file)
    monkeypatch.setattr(spotify.net, "is_online", lambda: False)
    monkeypatch.setattr(spotify, "ensure_desktop_running", lambda: True)
    monkeypatch.setattr(spotify.time, "sleep", lambda _s: None)

    started_uris = []
    monkeypatch.setattr(spotify.os, "startfile", lambda uri: started_uris.append(uri), raising=False)

    ui_calls = []
    monkeypatch.setattr(
        spotify,
        "_ui_play_track",
        lambda track_name, track_uri=None: ui_calls.append((track_name, track_uri)) or True,
    )

    reply = spotify.play_music("Starboy")
    assert "Starboy" in reply
    assert started_uris == ["spotify:album:starboy123"]
    assert ui_calls == [("Starboy", "spotify:track:starboy456")]


def test_spotify_offline_missing_song(monkeypatch, tmp_path):
    cache_file = tmp_path / "spotify_library.json"
    cache_file.write_text(
        json.dumps(
            [
                {
                    "name": "Starboy",
                    "artists": "The Weeknd",
                    "album": "Starboy",
                    "album_uri": "spotify:album:starboy123",
                    "track_uri": "spotify:track:starboy456",
                    "track_number": 1,
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(spotify, "LIBRARY_CACHE_PATH", cache_file)
    monkeypatch.setattr(spotify.net, "is_online", lambda: False)

    reply = spotify.play_music("Completely Unrelated Song XYZ")
    assert "downloaded music" in reply.lower()


def test_clean_music_query():
    assert spotify.clean_music_query("the song Bank on It") == ("Bank on It", "track")
    assert spotify.clean_music_query("the album After Hours on Spotify") == ("After Hours", "album")
    assert spotify.clean_music_query("playlist Chill Vibes") == ("Chill Vibes", "playlist")
    assert spotify.clean_music_query("artist The Weeknd") == ("The Weeknd", "artist")
    assert spotify.clean_music_query("Play misunderstood on Spotify Play misunderstood on Spotify") == (
        "misunderstood",
        "track",
    )


def test_spotify_online_no_api_plays_cleaned_query(monkeypatch):
    monkeypatch.setattr(spotify.net, "is_online", lambda: True)
    monkeypatch.setattr(spotify, "ensure_desktop_running", lambda: True)
    monkeypatch.setattr(spotify.time, "sleep", lambda _s: None)

    started_uris = []
    monkeypatch.setattr(spotify.os, "startfile", lambda uri: started_uris.append(uri), raising=False)

    ui_calls = []
    monkeypatch.setattr(
        spotify,
        "_ui_play_track",
        lambda track_name, track_uri=None, search_mode=False: ui_calls.append((track_name, search_mode)) or True,
    )

    reply = spotify.play_music("the song Bank on It on Spotify", cfg=SpotifyConfig(client_id=""))
    assert reply == "Playing Bank on It on Spotify."
    assert started_uris == ["spotify:search:Bank%20on%20It"]
    assert ui_calls == [("Bank on It", True)]


class _FakeUIAElem:
    def __init__(self, control_type: str, text: str, visible: bool = True, parent=None, children=None) -> None:
        self.element_info = type("Info", (), {"control_type": control_type})()
        self._text = text
        self._visible = visible
        self._parent = parent
        self._children = list(children or [])

    def window_text(self) -> str:
        return self._text

    def is_visible(self) -> bool:
        return self._visible

    def parent(self):
        return self._parent

    def descendants(self, control_type=None):
        out = []
        for child in self._children:
            if control_type is None or child.element_info.control_type == control_type:
                out.append(child)
            out.extend(child.descendants(control_type=control_type))
        return out


def test_search_heading_matches_rejects_home_and_stale_search():
    home_win = _FakeUIAElem("Window", "Spotify", children=[_FakeUIAElem("Group", "Main")])
    assert spotify._search_heading_matches(home_win, "misunderstood") is False

    stale_win = _FakeUIAElem(
        "Window",
        "Spotify",
        children=[_FakeUIAElem("Group", "Search for bank+on+it | Spotify")],
    )
    assert spotify._search_heading_matches(stale_win, "misunderstood") is False

    new_win = _FakeUIAElem(
        "Window",
        "Spotify",
        children=[_FakeUIAElem("Document", "Search for misunderstood | Spotify")],
    )
    assert spotify._search_heading_matches(new_win, "misunderstood") is True


def test_find_play_button_search_mode_requires_search_results_datagrid():
    home_only = _FakeUIAElem(
        "Window",
        "Spotify",
        children=[_FakeUIAElem("Button", "Play Duffel Bag")],
    )
    assert spotify._find_play_button(home_only, "misunderstood", search_mode=True) is None

    top_card = _FakeUIAElem("Group", "Misunderstood")
    play_holder = _FakeUIAElem("DataItem", "Play", parent=top_card)
    top_play_btn = _FakeUIAElem("Button", "Play", visible=True, parent=play_holder)
    play_holder._children.append(top_play_btn)
    top_card._children.append(play_holder)

    row_btn = _FakeUIAElem("Button", "Play Misunderstood", visible=True)
    offscreen_btn = _FakeUIAElem("Button", "Play Misunderstood", visible=False)
    search_grid = _FakeUIAElem(
        "DataGrid",
        "Search results",
        children=[top_card, row_btn, offscreen_btn],
    )
    search_win = _FakeUIAElem(
        "Window",
        "Spotify",
        children=[_FakeUIAElem("Button", "Play Duffel Bag"), search_grid],
    )
    picked = spotify._find_play_button(search_win, "misunderstood", search_mode=True)
    assert picked in (top_play_btn, row_btn)
    assert picked.window_text() in ("Play", "Play Misunderstood")
