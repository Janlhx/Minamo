"""Soporte para replays .osr (osrparse) y cálculo de pp/estrellas (rosu-pp-py).

Sirve tanto para subir archivos .osr al bot (scores unranked/loved/offline) como para estimar
el pp cuando la API de osu! devuelve `pp: null`.
"""
from __future__ import annotations

from osu_api import OsuAPI, OsuAPIError

_MOD_BITS = [
    ("NF", 1 << 0),
    ("EZ", 1 << 1),
    ("TD", 1 << 2),
    ("HD", 1 << 3),
    ("HR", 1 << 4),
    ("SD", 1 << 5),
    ("DT", 1 << 6),
    ("RX", 1 << 7),
    ("HT", 1 << 8),
    ("NC", 1 << 9),
    ("FL", 1 << 10),
    ("SO", 1 << 12),
    ("PF", 1 << 14),
]

_MOD_NAME_TO_BIT = {name: bit for name, bit in _MOD_BITS}


def mods_from_bitmask(bitmask: int) -> list[str]:
    mods = [name for name, bit in _MOD_BITS if bitmask & bit]
    if "NC" in mods and "DT" in mods:
        mods.remove("DT")
    if "PF" in mods and "SD" in mods:
        mods.remove("SD")
    return mods


def bitmask_from_mods(mods: list[str]) -> int:
    mask = 0
    for m in mods:
        up = m.upper()
        if up == "NC":
            mask |= _MOD_NAME_TO_BIT["DT"] | _MOD_NAME_TO_BIT["NC"]
        elif up == "PF":
            mask |= _MOD_NAME_TO_BIT["SD"] | _MOD_NAME_TO_BIT["PF"]
        elif up in _MOD_NAME_TO_BIT:
            mask |= _MOD_NAME_TO_BIT[up]
    return mask


def calc_accuracy_std(n300: int, n100: int, n50: int, nmiss: int) -> float:
    total = n300 + n100 + n50 + nmiss
    if total <= 0:
        return 0.0
    return (300 * n300 + 100 * n100 + 50 * n50) / (300 * total) * 100.0


def calc_grade_std(n300: int, n100: int, n50: int, nmiss: int, mods: list[str]) -> str:
    total = n300 + n100 + n50 + nmiss
    if total <= 0:
        return "D"
    hidden = any(m in ("HD", "FL") for m in mods)
    r300 = n300 / total
    r50 = n50 / total
    if r300 == 1.0:
        return "XH" if hidden else "X"
    if r300 > 0.9 and r50 <= 0.01 and nmiss == 0:
        return "SH" if hidden else "S"
    if (r300 > 0.8 and nmiss == 0) or r300 > 0.9:
        return "A"
    if (r300 > 0.7 and nmiss == 0) or r300 > 0.8:
        return "B"
    if r300 > 0.6:
        return "C"
    return "D"


def calc_pp_with_rosu(
    osu_bytes: bytes,
    mods: list[str] | int = 0,
    n300: int = 0,
    n100: int = 0,
    n50: int = 0,
    nmiss: int = 0,
    combo: int | None = None,
) -> dict | None:
    """Calcula pp, estrellas y max_combo a partir de un archivo .osu crudo con rosu-pp-py."""
    try:
        import rosu_pp_py as rosu
    except ImportError:
        return None

    bitmask = mods if isinstance(mods, int) else bitmask_from_mods(mods)
    bm = rosu.Beatmap(bytes=osu_bytes)
    perf = rosu.Performance(mods=bitmask, n300=int(n300), n100=int(n100), n50=int(n50), misses=int(nmiss))
    if combo is not None:
        perf.set_combo(int(combo))
    res = perf.calculate(bm)
    return {
        "pp": float(res.pp),
        "stars": float(res.difficulty.stars),
        "max_combo": int(res.difficulty.max_combo),
    }


def parse_osr_bytes(raw_bytes: bytes) -> dict:
    """Lee los metadatos principales de un replay .osr usando osrparse."""
    try:
        from osrparse import Replay, GameMode
    except ImportError as exc:
        raise OsuAPIError("Falta la librería `osrparse` para leer archivos .osr.") from exc

    try:
        rep = Replay.from_string(raw_bytes)
    except Exception as exc:
        raise OsuAPIError("No pude leer ese archivo .osr (¿está corrupto o incompleto?).") from exc

    if rep.mode != GameMode.STD:
        raise OsuAPIError("Por ahora el bot solo genera miniaturas de osu! standard (.osr de modo std).")

    raw_mask = int(rep.mods.value) if hasattr(rep.mods, "value") else int(rep.mods)
    mods = mods_from_bitmask(raw_mask)
    n300 = int(rep.count_300)
    n100 = int(rep.count_100)
    n50 = int(rep.count_50)
    nmiss = int(rep.count_miss)
    acc = calc_accuracy_std(n300, n100, n50, nmiss)
    rank = calc_grade_std(n300, n100, n50, nmiss, mods)

    return dict(
        beatmap_hash=rep.beatmap_hash,
        username=rep.username,
        mods=mods,
        mod_bitmask=raw_mask,
        n300=n300,
        n100=n100,
        n50=n50,
        nmiss=nmiss,
        combo=int(rep.max_combo),
        fc=bool(rep.perfect) and nmiss == 0,
        accuracy=acc,
        rank=rank,
    )


def thumbnail_data_from_osr(raw_bytes: bytes, api: OsuAPI) -> dict:
    """Convierte un replay .osr en el dict completo para render.py usando osu! API + rosu-pp-py."""
    rep = parse_osr_bytes(raw_bytes)
    bm = api.get_beatmap_by_checksum(rep["beatmap_hash"])
    bs = bm.get("beatmapset") or api._get(f"/beatmapsets/{bm['beatmapset_id']}")

    stars = float(bm["difficulty_rating"])
    max_combo = bm.get("max_combo")
    pp = None
    pp_estimated = False

    try:
        osu_bytes = api.download_osu_file(bm["id"])
        calc = calc_pp_with_rosu(
            osu_bytes,
            mods=rep["mod_bitmask"],
            n300=rep["n300"],
            n100=rep["n100"],
            n50=rep["n50"],
            nmiss=rep["nmiss"],
            combo=rep["combo"],
        )
        if calc:
            pp = calc["pp"]
            pp_estimated = True
            stars = calc["stars"]
            max_combo = calc["max_combo"]
    except Exception:
        stars = api._calc_stars(bm["id"], rep["mods"], stars)

    # Buscar perfil del jugador para avatar, país y rank
    country = "Colombia"
    country_code = ""
    country_rank = 0
    global_rank = 0
    avatar = b""
    username = rep["username"]
    try:
        user = api.get_user(rep["username"])
        username = user["username"]
        country_code = (user.get("country_code") or "").upper()
        country = (user.get("country") or {}).get("name") or country_code
        stats = user.get("statistics") or {}
        country_rank = stats.get("country_rank") or 0
        global_rank = stats.get("global_rank") or 0
        avatar = api._bytes(user["avatar_url"])
    except Exception:
        avatar = api._bytes("/images/layout/avatar-guest.png")

    cover = api._fetch_beatmap_bg(bs, bm.get("beatmapset_id"))

    return dict(
        title=bs["title"],
        artist=bs["artist"],
        diff_name=bm["version"],
        mapper=bs["creator"],
        stars=stars,
        pp=pp,
        pp_estimated=pp_estimated,
        accuracy=rep["accuracy"],
        rank=rep["rank"],
        fc=rep["fc"],
        n300=rep["n300"],
        n100=rep["n100"],
        n50=rep["n50"],
        nmiss=rep["nmiss"],
        combo=rep["combo"],
        max_combo=max_combo,
        mods=rep["mods"],
        username=username,
        country=country,
        country_code=country_code,
        country_rank=country_rank,
        global_rank=global_rank,
        cover=cover,
        avatar=avatar,
    )
