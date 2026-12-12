from elysia.audio.mic_guard import find_active_mic_apps


def test_find_active_mic_apps_filters_self_and_stopped():
    entries = [
        (r"C:#Users#nicho#AppData#Roaming#Zoom#bin#Zoom.exe", 134271527196646854, 0),
        (r"C:#Program Files#Google#Chrome#Application#chrome.exe", 134351747351767148, 134351747475062480),
        (r"C:#Users#nicho#Project#.venv#Scripts#python.exe", 134360000000000000, 0),
        (r"C:#Users#nicho#Project#.venv#Scripts#pythonw.exe", 134360000000000000, 0),
        (r"Microsoft.WindowsSoundRecorder_8wekyb3d8bbwe", 134360000000000000, 0),
        (r"C:#Users#nicho#AppData#Local#Discord#Discord.exe", 134360000000000000, 0),
    ]
    active = find_active_mic_apps(entries)
    assert active == ["Discord.exe", "Microsoft.WindowsSoundRecorder", "Zoom.exe"]


def test_find_active_mic_apps_empty_when_all_stopped():
    entries = [
        (r"C:#Program Files#Microsoft#Edge#Application#msedge.exe", 100, 200),
        (r"C:#Users#nicho#Project#.venv#Scripts#python.exe", 100, 0),
    ]
    assert find_active_mic_apps(entries) == []
