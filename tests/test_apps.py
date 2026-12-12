from elysia.skills.apps import (
    AppEntry,
    match_app,
    parse_appmanifest_acf,
    parse_libraryfolders_vdf,
)


def test_match_app_fuzzy():
    fake_index = [
        AppEntry(name="Counter-Strike 2", source="steam", launch_target="steam://rungameid/730"),
        AppEntry(name="Notepad", source="start", launch_target="shell:AppsFolder\\Notepad"),
        AppEntry(name="Valorant", source="epic", launch_target="com.epicgames.launcher://apps/val"),
    ]
    hit = match_app("counter strike", fake_index)
    assert hit is not None
    assert hit.name == "Counter-Strike 2"


def test_parse_libraryfolders_vdf():
    sample_vdf = '''
    "libraryfolders"
    {
        "0"
        {
            "path"      "C:\\\\Program Files (x86)\\\\Steam"
            "label"     ""
        }
        "1"
        {
            "path"      "D:\\\\SteamLibrary"
            "label"     "Games"
        }
    }
    '''
    paths = parse_libraryfolders_vdf(sample_vdf)
    assert paths == [r"C:\Program Files (x86)\Steam", r"D:\SteamLibrary"]


def test_parse_appmanifest_acf():
    sample_acf = '''
    "AppState"
    {
        "appid"     "730"
        "Universe"  "1"
        "name"      "Counter-Strike 2"
    }
    '''
    parsed = parse_appmanifest_acf(sample_acf)
    assert parsed == ("730", "Counter-Strike 2")
