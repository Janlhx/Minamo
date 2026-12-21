"""Prueba SIN red: verifica osu_api.py, parseo de URLs, replay_parser.py y render context."""
from unittest import mock
from osu_api import OsuAPI, OsuAPIError, parse_score_id, parse_beatmap_id
from replay_parser import mods_from_bitmask, bitmask_from_mods, calc_accuracy_std, calc_grade_std

BM = {
    "id": 1,
    "version": "Celestial",
    "difficulty_rating": 6.5,
    "max_combo": 1200,
    "beatmapset_id": 9,
    "beatmapset": {
        "title": "Kimi no Shiranai Monogatari",
        "artist": "supercell",
        "creator": "monstrata",
        "covers": {"cover@2x": "https://x/c.jpg"},
    },
}
USER = {
    "id": 7,
    "username": "Naylicia",
    "avatar_url": "/images/layout/avatar-guest.png",
    "country": {"name": "Colombia"},
    "country_code": "CO",
    "statistics": {"country_rank": 16, "global_rank": 1520},
}
NEW = {
    "id": 5,
    "user_id": 7,
    "beatmap_id": 1,
    "passed": True,
    "rank": "SH",
    "accuracy": 0.9916,
    "pp": 582.4,
    "max_combo": 1180,
    "is_perfect_combo": True,
    "mods": [{"acronym": "HD"}, {"acronym": "DT", "settings": {"speed_change": 1.5}}, {"acronym": "CL"}],
    "statistics": {"great": 900, "ok": 15, "meh": 0, "miss": 0},
}
LEGACY = {
    "id": 5,
    "user": {"id": 7},
    "beatmap": BM,
    "beatmapset": BM["beatmapset"],
    "passed": True,
    "rank": "S",
    "accuracy": 0.97,
    "pp": None,
    "max_combo": 500,
    "perfect": 0,
    "mods": ["HR"],
    "statistics": {"count_100": 3, "count_50": 1, "count_miss": 2},
}

# Parseo de URLs
assert parse_score_id(456789) == 456789
assert parse_score_id("https://osu.ppy.sh/scores/4567890123") == 4567890123
assert parse_score_id("https://osu.ppy.sh/scores/osu/4567890123") == 4567890123
assert parse_beatmap_id("https://osu.ppy.sh/beatmapsets/1234#osu/567890") == 567890
assert parse_beatmap_id("https://osu.ppy.sh/b/567890") == 567890

# Replay helpers
assert mods_from_bitmask(bitmask_from_mods(["HD", "NC"])) == ["HD", "NC"]
assert mods_from_bitmask(bitmask_from_mods(["HD", "DT"])) == ["HD", "DT"]
assert abs(calc_accuracy_std(900, 15, 0, 0) - 98.9071038) < 1e-4
assert calc_grade_std(900, 0, 0, 0, ["HD"]) == "XH"
assert calc_grade_std(900, 15, 0, 0, ["HD"]) == "SH"
assert calc_grade_std(900, 15, 0, 2, []) == "A"


def fake_get(self, path, **kw):
    if path.startswith("/beatmaps/"):
        return BM
    if path.startswith("/users/"):
        return USER
    raise AssertionError(path)


with mock.patch.object(OsuAPI, "_get", fake_get), \
     mock.patch.object(OsuAPI, "_bytes", lambda self, u: b"\x89PNG\r\n\x1a\nfake"), \
     mock.patch.object(OsuAPI, "_headers", lambda self: {}), \
     mock.patch.object(OsuAPI, "_estimate_pp", lambda self, *a, **kw: None), \
     mock.patch("osu_api.requests.Session.post") as post:
    post.return_value.json.return_value = {"attributes": {"star_rating": 9.1}}
    post.return_value.raise_for_status.return_value = None
    api = OsuAPI("1", "x")
    d = api._to_data(NEW)
    assert d["mods"] == ["HD", "DT"] and d["stars"] == 9.1 and d["fc"] and d["n100"] == 15 and d["combo"] == 1180, d
    assert abs(d["accuracy"] - 99.16) < 1e-9 and d["country"] == "Colombia" and d["country_code"] == "CO", d
    assert d["country_rank"] == 16 and d["global_rank"] == 1520 and d["rank"] == "SH", d

    d = api._to_data(LEGACY)
    assert d["pp"] is None and d["n100"] == 3 and d["n50"] == 1 and d["nmiss"] == 2 and not d["fc"] and d["mods"] == ["HR"], d
    try:
        api._to_data({**NEW, "passed": False})
        raise SystemExit("debió fallar")
    except OsuAPIError:
        pass

print("OK: osu_api, URL parsing y replay_parser verificados sin red")
