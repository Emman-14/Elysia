import os

from elysia.audio import ducking
from elysia.audio.ducking import AudioDucker


class _FakeProcess:
    def __init__(self, proc_name: str) -> None:
        self._name = proc_name

    def name(self) -> str:
        return self._name


class _FakeVolume:
    def __init__(self, initial: float) -> None:
        self.level = initial

    def GetMasterVolume(self) -> float:
        return self.level

    def SetMasterVolume(self, value: float, _ctx) -> None:
        self.level = value


class _FakeMeter:
    def __init__(self, peak: float) -> None:
        self._peak = peak

    def GetPeakValue(self) -> float:
        return self._peak


class _FakeCtl:
    def __init__(self, peak: float) -> None:
        self._meter = _FakeMeter(peak)

    def QueryInterface(self, _iface):
        return self._meter


class _FakeSession:
    def __init__(self, proc_name: str, pid: int, state: int, vol: float, peak: float) -> None:
        self.Process = _FakeProcess(proc_name)
        self.ProcessId = pid
        self.State = state
        self.SimpleAudioVolume = _FakeVolume(vol)
        self._ctl = _FakeCtl(peak)


def test_ducker_detects_other_playing_and_ignores_lighting_service(monkeypatch):
    monkeypatch.setattr(ducking.comtypes, "CoInitialize", lambda: None)

    lighting = _FakeSession("LightingService.exe", pid=5864, state=1, vol=1.0, peak=0.4)
    own = _FakeSession("python.exe", pid=os.getpid(), state=1, vol=1.0, peak=0.3)
    idle = _FakeSession("Grammarly.Desktop.exe", pid=30932, state=0, vol=1.0, peak=0.0)
    spotify = _FakeSession("Spotify.exe", pid=18552, state=1, vol=1.0, peak=0.2)

    ducker = AudioDucker(duck_factor=0.15)

    monkeypatch.setattr(ducking.AudioUtilities, "GetAllSessions", lambda: [lighting, own, idle])
    assert ducker.is_other_audio_playing() is False

    monkeypatch.setattr(ducking.AudioUtilities, "GetAllSessions", lambda: [lighting, own, idle, spotify])
    assert ducker.is_other_audio_playing() is True


def test_ducker_lowers_only_other_active_audio_and_restores(monkeypatch):
    monkeypatch.setattr(ducking.comtypes, "CoInitialize", lambda: None)

    lighting = _FakeSession("LightingService.exe", pid=5864, state=1, vol=1.0, peak=0.4)
    own = _FakeSession("python.exe", pid=os.getpid(), state=1, vol=1.0, peak=0.3)
    idle = _FakeSession("Grammarly.Desktop.exe", pid=30932, state=0, vol=0.8, peak=0.0)
    spotify = _FakeSession("Spotify.exe", pid=18552, state=1, vol=1.0, peak=0.2)

    monkeypatch.setattr(ducking.AudioUtilities, "GetAllSessions", lambda: [lighting, own, idle, spotify])

    ducker = AudioDucker(duck_factor=0.15)
    with ducker.ducked():
        assert spotify.SimpleAudioVolume.level == 0.15
        assert lighting.SimpleAudioVolume.level == 1.0
        assert own.SimpleAudioVolume.level == 1.0
        assert idle.SimpleAudioVolume.level == 0.8

        # Nested duck should not overwrite saved original volume
        with ducker.ducked():
            assert spotify.SimpleAudioVolume.level == 0.15
        # Still inside outer ducked block
        assert spotify.SimpleAudioVolume.level == 0.15

    assert spotify.SimpleAudioVolume.level == 1.0


def test_ducker_full_mute_and_restore(monkeypatch):
    monkeypatch.setattr(ducking.comtypes, "CoInitialize", lambda: None)
    monkeypatch.setattr(ducking.time, "sleep", lambda _s: None)

    spotify = _FakeSession("Spotify.exe", pid=18552, state=1, vol=0.9, peak=0.2)
    monkeypatch.setattr(ducking.AudioUtilities, "GetAllSessions", lambda: [spotify])

    ducker = AudioDucker(duck_factor=0.0)
    with ducker.ducked():
        assert spotify.SimpleAudioVolume.level == 0.0
        assert ducker.is_other_audio_playing() is True

    assert spotify.SimpleAudioVolume.level == 0.9
