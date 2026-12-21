"""Prueba rápida con la API real. Corre esto en tu PC (el sandbox de Claude no llega a osu.ppy.sh).

    export OSU_CLIENT_ID=12345 OSU_CLIENT_SECRET=xxxx        (en Windows: set en vez de export)
    python try_api.py --score 4567890123
    python try_api.py --user Naylicia                 # su score más reciente (pasado)
    python try_api.py --user Naylicia --best 1        # su top play #1
    python try_api.py --user Naylicia --map 129891    # su mejor score en ese mapa
    añade --skin lazer / default_reforged / miketakular y --dump para guardar los JSON crudos
"""
import argparse, asyncio, json
from pathlib import Path
from osu_api import OsuAPI, OsuAPIError
from render import ThumbnailRenderer

ap = argparse.ArgumentParser()
g = ap.add_mutually_exclusive_group(required=True)
g.add_argument("--score", type=int); g.add_argument("--user")
ap.add_argument("--best", type=int, metavar="N", help="top play número N (1 = el mejor)")
ap.add_argument("--map", type=int, metavar="BEATMAP_ID"); ap.add_argument("--skin", default="default")
ap.add_argument("--out", default="out/api.png"); ap.add_argument("--dump", action="store_true")
a = ap.parse_args()

api = OsuAPI()
try:
    if a.score:
        data = api.thumbnail_data(a.score)
    else:
        data = api.thumbnail_data_user(a.user, kind="best" if a.best else "recent",
                                       index=(a.best or 1) - 1, beatmap_id=a.map)
except OsuAPIError as e:
    raise SystemExit(f"Error: {e}")
finally:
    if a.dump and api.last_raw:
        Path("out").mkdir(exist_ok=True); Path("out/raw.json").write_text(json.dumps(api.last_raw, indent=2, ensure_ascii=False))
        print("JSON crudo -> out/raw.json (si algo sale raro, pásamelo SIN tu client_secret; no lo incluye)")

print({k: v for k, v in data.items() if k not in ("cover", "avatar")})
async def main():
    r = ThumbnailRenderer(); await r.start()
    Path(a.out).parent.mkdir(exist_ok=True); Path(a.out).write_bytes(await r.render(data, a.skin)); await r.close()
    print("listo ->", a.out)
asyncio.run(main())
