from datetime import datetime
import time

from elysia.brain.activity import ActivityLog, describe_tool_action
from elysia.brain.prompts import build_system_prompt


def test_describe_tool_action_covers_common_tools():
    assert describe_tool_action("open_app", {"name": "Spotify"}) == "opened Spotify"
    assert describe_tool_action("play_music", {"query": "Misunderstood"}) == "played Misunderstood on Spotify"
    assert describe_tool_action("set_volume", {"level": 40}) == "set the volume to 40%"
    assert describe_tool_action("change_volume", {"delta": -10}) == "turned the volume down"
    assert describe_tool_action("media_control", {"action": "next"}) == "skipped to the next track"
    assert describe_tool_action("get_time", {}) == "checked the time"


def test_activity_log_filters_last_60_minutes_and_persists(tmp_path):
    log_path = tmp_path / "activity.jsonl"
    now = time.time()

    log = ActivityLog(path=log_path)
    log.record("opened old app", ts=now - 65 * 60)  # outside 60-min window
    log.record_tool("play_music", {"query": "Calm Down"}, ts=now - 25 * 60)
    log.record("woke up and got ready", kind="system", ts=now - 10)

    reloaded = ActivityLog(path=log_path)
    recent = reloaded.recent_entries(window_minutes=60, now_ts=now)
    assert [e["summary"] for e in recent] == [
        "played Calm Down on Spotify",
        "woke up and got ready",
    ]

    summary = reloaded.format_for_prompt(window_minutes=60, now_ts=now)
    assert "25 minutes ago: played Calm Down on Spotify" in summary
    assert "just now: woke up and got ready" in summary
    assert "opened old app" not in summary


def test_activity_log_ignores_meta_queries_and_handles_empty_hour():
    now = 20_000.0
    log = ActivityLog()
    log.record_chat("How are you?", ts=now)
    log.record_chat("What have you been up to in the past hour?", ts=now)
    log.record_chat("Hey", ts=now)
    assert log.recent_entries(window_minutes=60, now_ts=now) == []
    assert "chilling and waiting" in log.format_for_prompt(window_minutes=60, now_ts=now)

    log.record_chat("tell me a fun fact about space", ts=now - 60)
    summary = log.format_for_prompt(window_minutes=60, now_ts=now)
    assert "1 minute ago: chatted with you about 'tell me a fun fact about space'" == summary


def test_build_system_prompt_includes_human_persona_and_recent_activity():
    prompt = build_system_prompt(
        now=datetime(2026, 12, 13, 1, 30),
        recent_activity="5 minutes ago: played Calm Down on Spotify",
    )
    assert "human-like" in prompt
    assert "As an AI" in prompt
    assert "5 minutes ago: played Calm Down on Spotify" in prompt
