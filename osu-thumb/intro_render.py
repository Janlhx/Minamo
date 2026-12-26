"""Genera una intro orbital animada original para Minamo y la superpone sobre un video de danser.

Uso:
  python intro_render.py replay.osr                  # render completo (requiere DANSER_DIR en .env)
  python intro_render.py replay.osr --preview        # guarda 2 PNGs de prueba (jugador y mapa) sin danser

Variables en .env (en Minamo/.env o osu-thumb/.env):
  OSU_CLIENT_ID        Client ID OAuth de osu!
  OSU_CLIENT_SECRET    Client Secret OAuth de osu!
  DANSER_DIR           Carpeta donde está danser-cli.exe
  DANSER_PROFILE       (Opcional) nombre del perfil de settings de danser
  DANSER_VIDEOS_DIR    (Opcional) carpeta de salida si la cambiaste en danser
  INTRO_FREEZE_START   (Opcional) true para congelar el primer frame del gameplay durante la intro
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from osu_api import OsuAPI, OsuAPIError
from replay_parser import bitmask_from_mods, mods_from_bitmask, parse_osr_bytes

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parent / ".env")

TEMPLATE = ROOT / "templates" / "intro_orbital.html"
DURATION = 4.6
FPS = 60
WIDTH_BASE = 1456
HEIGHT_BASE = 819


def _adjust_map_stats(bm: dict, mod_bitmask: int) -> dict:
    ar = float(bm["ar"])
    od = float(bm["accuracy"])
    cs = float(bm["cs"])
    hp = float(bm["drain"])
    if mod_bitmask & 16:  # HR
        ar, od, hp, cs = min(ar * 1.4, 10), min(od * 1.4, 10), min(hp * 1.4, 10), min(cs * 1.3, 10)
    if mod_bitmask & 2:  # EZ
        ar, od, hp, cs = ar / 2, od / 2, hp / 2, cs / 2
    vel = 1.5 if (mod_bitmask & (64 | 512)) else 0.75 if (mod_bitmask & 256) else 1.0
    ar_ms = (1200 + 120 * (5 - ar) if ar < 5 else 1200 - 150 * (ar - 5)) / vel
    od_ms = (80 - 6 * od) / vel
    ar_eff = 5 + (1200 - ar_ms) / (120 if ar_ms > 1200 else 150)
    od_eff = (80 - od_ms) / 6
    return dict(
        ar=ar_eff,
        od=od_eff,
        cs=cs,
        hp=hp,
        ar_ms=round(ar_ms),
        od_ms=round(od_ms, 1),
        bpm=float(bm["bpm"]) * vel,
    )


def _data_uri(raw: bytes, fallback: str = "image/jpeg") -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = fallback
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def _calc_strains_rosu(osu_bytes: bytes, mod_bitmask: int) -> dict:
    import rosu_pp_py as rosu

    bm = rosu.Beatmap(bytes=osu_bytes)
    s = rosu.Difficulty(mods=mod_bitmask).strains(bm)
    return {
        "aim": [float(x) for x in s.aim],
        "speed": [float(x) for x in s.speed],
        "paso": float(s.section_length),
    }


def fetch_intro_data(replay_path: Path, api: OsuAPI) -> dict:
    rep = parse_osr_bytes(replay_path.read_bytes())
    u = api.get_user(rep["username"])
    bm = api.get_beatmap_by_checksum(rep["beatmap_hash"])
    bs = bm.get("beatmapset") or api._get(f"/beatmapsets/{bm['beatmapset_id']}")
    st = u.get("statistics") or {}

    stars = api._calc_stars(bm["id"], rep["mods"], float(bm["difficulty_rating"]))
    osu_bytes = api.download_osu_file(bm["id"])

    meses = u.get("monthly_playcounts") or []
    etiquetas, visto = [], None
    for i, m in enumerate(meses):
        anio = m["start_date"][:4]
        if anio != visto and int(anio) % 2 == 0:
            etiquetas.append([i, anio])
        visto = anio

    avatar_raw = api._bytes(u["avatar_url"])
    cover_raw = api._fetch_beatmap_bg(bs, bm.get("beatmapset_id"))
    country_code = (u.get("country_code") or "").upper()
    country_name = (u.get("country") or {}).get("name") or country_code

    return {
        "jugador": {
            "nombre": u["username"],
            "avatar": _data_uri(avatar_raw),
            "pais": country_code,
            "pais_nombre": country_name,
            "rank": st.get("global_rank"),
            "rank_pais": st.get("country_rank"),
            "pp": st.get("pp"),
            "partidas": st.get("play_count"),
            "horas": (st.get("play_time") or 0) / 3600.0,
            "historial": [int(m["count"]) for m in meses],
            "etiquetas": etiquetas,
        },
        "mapa": {
            **_adjust_map_stats(bm, rep["mod_bitmask"]),
            "titulo": bs["title"],
            "artista": bs["artist"],
            "dificultad": bm["version"],
            "cover": _data_uri(cover_raw),
            "mapper": bs["creator"],
            "favs": bs.get("favourite_count") or 0,
            "plays": bs.get("play_count") or 0,
            "estrellas": stars,
            "mods_bits": rep["mod_bitmask"] & (2 | 16 | 64 | 256 | 1024),
            "mods_list": rep["mods"],
            "fuerzas": _calc_strains_rosu(osu_bytes, rep["mod_bitmask"]),
            "_osu_text": osu_bytes.decode("utf-8-sig", "replace"),
        },
    }


def _find_program(danser_dir: str, name: str) -> str:
    base = Path(danser_dir)
    for candidate in (
        base / f"{name}.exe",
        base / "ffmpeg" / f"{name}.exe",
        base / "ffmpeg" / "bin" / f"{name}.exe",
    ):
        if candidate.exists():
            return str(candidate)
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"No encuentro {name}. Revisa DANSER_DIR en tu .env.")
    return found


def _get_ffmpeg() -> str:
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise SystemExit("Falta ffmpeg. Instala `pip install imageio-ffmpeg` o agrega ffmpeg al PATH.") from exc


def _run_danser(cmd: list[str], cwd: Path) -> str:
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = []
    for line in p.stdout:
        print(line, end="")
        lines.append(line)
    if p.wait():
        raise RuntimeError("danser terminó con error")
    return "".join(lines)


def _parse_danser_stars(log: str) -> dict:
    m = re.search(r"Stars:(.*?)SS PP:(.*?Total:\s+[\d.]+)", log, re.S)
    if not m:
        return {}
    s = {k.lower(): float(v) for k, v in re.findall(r"(Aim|Speed|Reading|Total):\s+([\d.]+)", m[1])}
    s["pp"] = float(re.search(r"Total:\s+([\d.]+)", m[2])[1])
    return s


def _render_chunk(info: dict, out_dir: str, width: int, start_idx: int, step: int):
    scale = width / WIDTH_BASE
    total_frames = round(DURATION * FPS)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH_BASE, "height": HEIGHT_BASE}, device_scale_factor=scale)
        page.goto(TEMPLATE.as_uri())
        page.evaluate("d => init(d)", info)
        cdp = page.context.new_cdp_session(page)
        cdp.send(
            "Emulation.setDeviceMetricsOverride",
            {"width": WIDTH_BASE, "height": HEIGHT_BASE, "deviceScaleFactor": scale, "mobile": False},
        )
        cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        out_path = Path(out_dir)
        for i in range(start_idx, total_frames, step):
            page.evaluate("t => render(t)", i / FPS)
            shot = cdp.send(
                "Page.captureScreenshot",
                {
                    "format": "png",
                    "optimizeForSpeed": True,
                    "clip": {"x": 0, "y": 0, "width": WIDTH_BASE, "height": HEIGHT_BASE, "scale": 1},
                    "captureBeyondViewport": False,
                },
            )
            (out_path / f"{i:04d}.png").write_bytes(base64.b64decode(shot["data"]))
        browser.close()


def _render_frames(info: dict, out_dir: Path, width: int):
    clean = json.loads(json.dumps(info))
    clean["mapa"].pop("_osu_text", None)
    workers = max(1, min(4, os.cpu_count() or 1))
    total = round(DURATION * FPS)
    t0 = time.time()
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(_render_chunk, clean, str(out_dir), width, k, workers) for k in range(workers)]
        while not all(j.done() for j in jobs):
            print(f"\r  cuadro {len(list(out_dir.glob('*.png')))}/{total}", end="", flush=True)
            time.sleep(0.8)
        for j in jobs:
            j.result()
    print(f"\r  {total} cuadros renderizados en {time.time() - t0:.1f}s")


def render_preview(info: dict, out_prefix: Path):
    clean = json.loads(json.dumps(info))
    clean["mapa"].pop("_osu_text", None)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH_BASE, "height": HEIGHT_BASE})
        page.goto(TEMPLATE.as_uri())
        page.evaluate("d => init(d)", clean)
        for label, t in (("player", 1.25), ("map", 3.35)):
            page.evaluate("t => render(t)", t)
            dst = out_prefix.with_name(f"{out_prefix.name}_{label}.png")
            page.screenshot(path=str(dst), omit_background=False)
            print("Preview ->", dst)
        browser.close()


def overlay_intro(video: Path, info: dict, output: Path, danser_dir: str, freeze_start: bool):
    ffmpeg = _get_ffmpeg()
    ffprobe = _find_program(danser_dir, "ffprobe")
    meta = json.loads(subprocess.check_output([ffprobe, "-v", "error", "-show_streams", "-of", "json", str(video)]))["streams"]
    v = next(s for s in meta if s["codec_type"] == "video")
    width, height = int(v["width"]), int(v["height"])
    has_audio = any(s["codec_type"] == "audio" for s in meta)

    with tempfile.TemporaryDirectory() as tmp:
        print("Dibujando intro orbital...")
        _render_frames(info, Path(tmp), width)
        base = "[0:v]null[b]"
        audio = ["-map", "0:a?", "-c:a", "copy"]
        if freeze_start:
            base = f"[0:v]tpad=start_duration={DURATION}:start_mode=clone[b]"
            if has_audio:
                audio = ["-map", "0:a", "-af", f"adelay={int(DURATION * 1000)}:all=1", "-c:a", "aac", "-b:a", "256k"]
        flt = f"{base};[1:v]scale={width}:{height}[i];[b][i]overlay=eof_action=pass,format=yuv420p[v]"
        print("Uniendo intro al video...")
        subprocess.run(
            [
                ffmpeg, "-y", "-v", "error", "-stats",
                "-i", str(video),
                "-framerate", str(FPS), "-i", str(Path(tmp) / "%04d.png"),
                "-filter_complex", flt,
                "-map", "[v]", *audio,
                "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                str(output),
            ],
            check=True,
        )


def process_replay(replay_path: Path, preview_only: bool = False):
    api = OsuAPI()
    print(f"\n== {replay_path.name}\nObteniendo datos desde osu! API v2...")
    info = fetch_intro_data(replay_path, api)

    if preview_only:
        render_preview(info, ROOT / "out" / f"intro_{replay_path.stem}")
        return

    danser_dir = os.environ.get("DANSER_DIR", "").strip()
    if not danser_dir:
        raise SystemExit("Falta DANSER_DIR en tu .env (ej: DANSER_DIR=C:/Users/tu_usuario/Desktop/danser).")

    base = Path(danser_dir)
    out_name = f"minamo_{int(time.time())}"
    cmd = [_find_program(danser_dir, "danser-cli"), f"-replay={replay_path.resolve()}", f"-out={out_name}"]
    profile = os.environ.get("DANSER_PROFILE", "").strip()
    if profile:
        cmd.append(f"-settings={profile}")

    print("Renderizando replay con danser...")
    stars = _parse_danser_stars(_run_danser(cmd, base))
    if stars:
        info["mapa"]["estrellas"] = stars["total"]
        info["mapa"]["danser"] = stars

    videos_dir = Path(os.environ.get("DANSER_VIDEOS_DIR", "").strip() or (base / "videos"))
    matches = list(videos_dir.glob(f"{out_name}.*"))
    if not matches:
        raise SystemExit(f"danser no dejó ningún video en {videos_dir}")

    freeze_start = os.environ.get("INTRO_FREEZE_START", "false").strip().lower() in ("1", "true", "yes", "si")
    final_out = replay_path.with_name(f"{replay_path.stem}_minamo_intro.mp4")
    overlay_intro(matches[0], info, final_out, danser_dir, freeze_start)
    print("Listo ->", final_out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Renderiza intro orbital Minamo sobre replay con danser")
    ap.add_argument("replays", nargs="+", help="Uno o varios archivos .osr")
    ap.add_argument("--preview", action="store_true", help="Solo genera PNGs de prueba (sin danser)")
    args = ap.parse_args()
    for r in args.replays:
        process_replay(Path(r), preview_only=args.preview)
