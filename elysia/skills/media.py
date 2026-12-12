from __future__ import annotations

import ctypes
import logging
import time

import comtypes
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

log = logging.getLogger(__name__)

_VK_MEDIA_NEXT_TRACK = 0xB0
_VK_MEDIA_PREV_TRACK = 0xB1
_VK_MEDIA_STOP = 0xB2
_VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYEVENTF_KEYUP = 0x0002


def _send_vk(vk_code: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk_code, 0, _KEYEVENTF_KEYUP, 0)


def media_control(action: str) -> str:
    act = (action or "").strip().lower()
    mapping = {
        "play": (_VK_MEDIA_PLAY_PAUSE, "Toggled playback."),
        "pause": (_VK_MEDIA_PLAY_PAUSE, "Paused media."),
        "toggle": (_VK_MEDIA_PLAY_PAUSE, "Toggled playback."),
        "resume": (_VK_MEDIA_PLAY_PAUSE, "Resumed playback."),
        "next": (_VK_MEDIA_NEXT_TRACK, "Skipped to the next track."),
        "skip": (_VK_MEDIA_NEXT_TRACK, "Skipped to the next track."),
        "previous": (_VK_MEDIA_PREV_TRACK, "Went back to the previous track."),
        "prev": (_VK_MEDIA_PREV_TRACK, "Went back to the previous track."),
        "stop": (_VK_MEDIA_STOP, "Stopped playback."),
    }
    entry = mapping.get(act)
    if not entry:
        return f"Unknown media action: {action}."
    vk, reply = entry
    _send_vk(vk)
    return reply


def _get_endpoint_volume():
    comtypes.CoInitialize()
    devices = AudioUtilities.GetSpeakers()
    # Newer pycaw exposes .EndpointVolume directly; older pycaw uses .Activate(...)
    endpoint = getattr(devices, "EndpointVolume", None)
    if endpoint is not None:
        return endpoint
    interface = devices.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return interface.QueryInterface(IAudioEndpointVolume)


def set_volume(level: int) -> str:
    clamped = max(0, min(100, int(level)))
    try:
        vol = _get_endpoint_volume()
        vol.SetMasterVolumeLevelScalar(clamped / 100.0, None)
        if clamped > 0:
            vol.SetMute(0, None)
        return f"Volume set to {clamped} percent."
    except Exception as exc:
        log.error("set_volume failed: %s", exc)
        return "I couldn't change the volume."


def change_volume(delta: int) -> str:
    try:
        vol = _get_endpoint_volume()
        current = round(float(vol.GetMasterVolumeLevelScalar()) * 100)
        target = max(0, min(100, current + int(delta)))
        vol.SetMasterVolumeLevelScalar(target / 100.0, None)
        if target > 0:
            vol.SetMute(0, None)
        return f"Volume is now {target} percent."
    except Exception as exc:
        log.error("change_volume failed: %s", exc)
        return "I couldn't adjust the volume."


def mute(on: bool = True) -> str:
    try:
        vol = _get_endpoint_volume()
        vol.SetMute(1 if on else 0, None)
        return "Audio muted." if on else "Audio unmuted."
    except Exception as exc:
        log.error("mute failed: %s", exc)
        return "I couldn't change mute state."
