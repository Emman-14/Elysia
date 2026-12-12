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
