"""Render de miniaturas de osu! con HTML + Playwright.

Uso CLI:  python render.py sample_data.json out/thumb.png [skin]
En el bot: crea un ThumbnailRenderer, llama start() una vez y render(data) por cada comando.
"""
import asyncio, base64, json, math, random, sys
from functools import lru_cache
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.async_api import async_playwright

ROOT = Path(__file__).parent
env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))

# Espectro de dificultad de osu! (estrellas -> color)
_STOPS = [(0.1, "#4290fb"), (1.25, "#4fc0ff"), (2.0, "#4fffd5"), (2.5, "#7cff4f"), (3.3, "#f6f05c"),
          (4.2, "#ff8068"), (4.9, "#ff4e6f"), (5.8, "#c645b8"), (6.7, "#6563de"), (7.7, "#18158e"), (9.0, "#2b2b3a")]
GRADES = {  # letra mostrada, color arriba, color abajo, tamaño de fuente
    "XH": ("SS", "#ffffff", "#aeb8c8", 150), "X": ("SS", "#fff0a6", "#ffb43a", 150),
    "SH": ("S", "#ffffff", "#aeb8c8", 245), "S": ("S", "#fff0a6", "#ffb43a", 245),
    "A": ("A", "#b8ff9c", "#4fcf5a", 245), "B": ("B", "#a8d8ff", "#4a8cf0", 245),
    "C": ("C", "#dcb8ff", "#9a5be0", 245), "D": ("D", "#ffb0b0", "#e04a4a", 245),
}
MOD_COLORS = {"HD": "#ffd34d", "DT": "#66c2ff", "NC": "#c28bff", "HR": "#ff6b6b", "EZ": "#7be38a",
              "FL": "#e6e6e6", "NF": "#c9c9d6", "HT": "#ffa86b", "SO": "#d8c4ff", "SD": "#ffb0c8", "PF": "#ffe27a"}


SKINS = ROOT / "skins"


def _prep_icon(path: Path, max_side: int = 700):
    """Recorta el icono a su parte visible y lo reduce si es enorme -> data URI.
    Muchas skins traen los rank en lienzos gigantes con marcas sueltas: en imágenes grandes se queda con el
    componente más grande (el anillo), que contiene la letra. Necesita numpy+scipy; sin ellos recorta por alfa."""
    import io
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    arr = np.array(im)
    m = arr[:, :, 3] > 20
    if not m.any():
        return None
    arr[~m, 3] = 0  # borra píxeles casi invisibles (algunas skins traen fondos translúcidos que se ven como rectángulos)
    im = Image.fromarray(arr, "RGBA")
    try:
        if max(im.size) > 1000:
            import scipy.ndimage as ndi
            lab, n = ndi.label(ndi.binary_dilation(m, iterations=12))
            k = int(np.argmax(ndi.sum(m, lab, range(1, n + 1)))) + 1
            m = m & (lab == k)
    except ImportError:
        pass
    ys, xs = np.where(m)
    im = im.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    if max(im.size) > max_side:
        sc = max_side / max(im.size)
        im = im.resize((round(im.width * sc), round(im.height * sc)), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _darken(hex_color: str, f: float = 0.6) -> str:
    r, g, b = (int(int(hex_color[i:i + 2], 16) * f) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (r, g, b)


def _load_font_faces() -> str:
    """Incrusta fuentes locales desde fonts/ (p. ej. Poppins-*.ttf o .woff2) como @font-face."""
    fonts_dir = ROOT / "fonts"
    if not fonts_dir.exists():
        return ""
    rules = []
    weights = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700, "ExtraBold": 800}
    for p in sorted(fonts_dir.glob("*")):
        if p.suffix.lower() not in (".ttf", ".woff2", ".otf"):
            continue
        stem = p.stem
        weight = next((w for k, w in weights.items() if k.lower() in stem.lower()), 400)
        family = stem.split("-")[0]
        fmt = "woff2" if p.suffix.lower() == ".woff2" else "opentype" if p.suffix.lower() == ".otf" else "truetype"
        mime = "font/woff2" if fmt == "woff2" else "font/otf" if fmt == "opentype" else "font/ttf"
        b64 = base64.b64encode(p.read_bytes()).decode()
        rules.append(
            f'@font-face {{ font-family: "{family}"; font-weight: {weight}; font-style: normal; '
            f'src: url("data:{mime};base64,{b64}") format("{fmt}"); }}'
        )
    return "\n  ".join(rules)


def _detect_mime(raw: bytes, fallback: str = "image/jpeg") -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return fallback


@lru_cache(maxsize=16)
def load_skin(name: str = "default") -> dict:
    """Skin = carpeta skins/<name>/ con skin.json (ver README). Lo que falte cae al estilo propio de la plantilla.
    Se cachea: si cambias archivos de una skin, reinicia el proceso."""
    if not name or any(sep in name for sep in ("/", "\\", "..")):
        name = "default"
    base = SKINS / name
    cfg_path = base / "skin.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    def img(rel): return _prep_icon(base / rel) if rel and (base / rel).exists() else None
    return dict(
        accent=cfg.get("accent", "#ff66aa"), glow=cfg.get("glow"),
        keep_ring=cfg.get("keep_ring", False),  # True: el rank de la skin es solo la letra, se mantiene el anillo propio
        mod_h=cfg.get("mod_height", 84), hit_h=cfg.get("hit_height", 40),
        grades={k: img(v) for k, v in cfg.get("grades", {}).items()},
        mods={k: img(v) for k, v in cfg.get("mods", {}).items()},
        hits={k: img(v) for k, v in cfg.get("hits", {}).items()},
        # glifos de mods (iconos sueltos, p. ej. los de lazer): se dibujan dentro de un badge de color propio
        mod_glyphs={k: img(v) for k, v in cfg.get("mod_glyphs", {}).items()},
        mod_colors=cfg.get("mod_colors", {}),
    )


def _hex(c): return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def star_color(v: float):
    if v <= _STOPS[0][0]: col = _hex(_STOPS[0][1])
    elif v >= _STOPS[-1][0]: col = _hex(_STOPS[-1][1])
    else:
        for (a, ca), (b, cb) in zip(_STOPS, _STOPS[1:]):
            if a <= v <= b:
                t = (v - a) / (b - a)
                col = tuple(round(x + (y - x) * t) for x, y in zip(_hex(ca), _hex(cb)))
                break
    lum = (0.299 * col[0] + 0.587 * col[1] + 0.114 * col[2])
    return "#%02x%02x%02x" % col, ("#1b1220" if lum > 150 else "#ffffff")


def data_uri(src) -> str:
    """Acepta ruta, data URI o bytes (portada/avatar descargados por la API)."""
    if isinstance(src, str) and src.startswith("data:"):
        return src
    if isinstance(src, (str, Path)):
        p = Path(src)
        raw = p.read_bytes()
        ext_mime = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(p.suffix.lower(), "image/jpeg")
        mime = _detect_mime(raw, ext_mime)
    else:
        raw = src
        mime = _detect_mime(raw, "image/jpeg")
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def _ticks():
    out = []
    for i in range(72):
        major = i % 6 == 0
        out.append(dict(deg=i * 5, y1=220 - (194 if major else 197), y2=220 - (206 if major else 202),
                        w=2.6 if major else 1.6, o=0.5 if major else 0.22))
    return out


def _fmt_int(v: int) -> str:
    return f"{int(v):,}".replace(",", ".")


def _build_badge(d: dict):
    """Devuelve (texto, variante) para el chip superior izquierdo ('fc' | 'miss' | 'sb' | None)."""
    override = (d.get("badge") or "").strip()
    if override:
        low = override.lower()
        kind = "fc" if "fc" in low else "miss" if "miss" in low else "sb"
        return override, kind
    if d.get("fc"):
        return "FC", "fc"
    nmiss = int(d.get("nmiss") or 0)
    if nmiss == 1:
        return "1x Miss", "miss"
    combo = d.get("combo")
    bm_max_combo = d.get("max_combo")
    if nmiss == 0 and combo and bm_max_combo and int(combo) < int(bm_max_combo) - 5:
        return "SB", "sb"
    return None, None


def _build_title_size(title: str) -> int:
    n = len(title)
    if n <= 24:
        return 46
    if n <= 34:
        return 42
    if n <= 46:
        return 36
    if n <= 60:
        return 31
    return 27


def build_context(d: dict, skin: dict) -> dict:
    g = GRADES.get(d["rank"], GRADES["D"])
    color, text = star_color(float(d["stars"]))
    mods = d.get("mods", [])
    pp_val = d.get("pp")
    pp_num = round(float(pp_val)) if pp_val is not None and float(pp_val) > 0 else None
    pp_est = bool(d.get("pp_estimated"))
    rng = random.Random(int((pp_val or 0) * 100) + len(d["title"]))
    particles = [dict(x=rng.randint(10, 1270), y=rng.randint(10, 710), r=round(rng.uniform(1, 3.2), 1),
                      o=round(rng.uniform(.12, .55), 2)) for _ in range(46)]
    circ = 2 * math.pi * 166
    frac = max(0.0, min(1.0, float(d["accuracy"]) / 100))
    hits = [dict(n=d["n100"], label="100", color="#7be38a", angle=20, img=skin["hits"].get("100")),
            dict(n=d["n50"], label="50", color="#ffd34d", angle=38, img=skin["hits"].get("50")),
            dict(n=d["nmiss"], label="miss", color="#ff6b6b", angle=56, img=skin["hits"].get("miss"))]

    country = d.get("country") or "Colombia"
    country_code = (d.get("country_code") or "").upper()
    is_colombia = country_code == "CO" or country.strip().lower() == "colombia"
    c_rank = int(d.get("country_rank") or 0)
    g_rank = int(d.get("global_rank") or 0)
    if c_rank > 0:
        rank_prefix = f"#{_fmt_int(c_rank)}"
        rank_suffix = f"en {country}"
    elif g_rank > 0:
        rank_prefix = f"#{_fmt_int(g_rank)}"
        rank_suffix = "global"
    else:
        rank_prefix = ""
        rank_suffix = country

    badge_text, badge_kind = _build_badge(d)

    return dict(
        font_faces=_load_font_faces(),
        title=d["title"], artist=d["artist"], diff_name=d["diff_name"], mapper=d["mapper"],
        stars=dict(value=f'{float(d["stars"]):.2f}', color=color, text=text),
        pp=pp_num, pp_est=pp_est,
        accuracy=f'{float(d["accuracy"]):.2f}'.replace(".", ","),
        badge_text=badge_text, badge_kind=badge_kind,
        combo=_fmt_int(d["combo"]) if d.get("combo") else None,
        hits=hits,
        grade=dict(letter=g[0], size=g[3],
                   c1=skin["glow"] or g[1], c2=_darken(skin["glow"]) if skin["glow"] else g[2]),
        grade_img=skin["grades"].get(d["rank"]), skin_ring=bool(skin["grades"].get(d["rank"])) and not skin["keep_ring"],
        mod_h=skin["mod_h"], hit_h=skin["hit_h"],
        mods=[dict(name=m, color=skin["mod_colors"].get(m) or MOD_COLORS.get(m, "#e8e8e8"), img=skin["mods"].get(m),
                   glyph=skin["mod_glyphs"].get(m),
                   angle=(i - (len(mods) - 1) / 2) * 19) for i, m in enumerate(mods)],
        title_size=_build_title_size(d["title"]),
        accent=skin["accent"], particles=particles, ticks=_ticks(),
        arc=dict(on=round(circ * frac, 1), total=round(circ, 1)),
        username=d["username"], country=country, is_colombia=is_colombia,
        rank_prefix=rank_prefix, rank_suffix=rank_suffix,
        cover=data_uri(d["cover"]), avatar=data_uri(d["avatar"]),
    )


STYLES = {
    "cpol": "cpol.html",
    "split": "split.html",
    "orbital": "thumbnail.html",
}


class ThumbnailRenderer:
    def __init__(self): self._pw = self._browser = None

    async def start(self):
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch()

    async def close(self):
        await self._browser.close(); await self._pw.stop()

    async def render(self, data: dict, skin: str = "lighis_tsmts", estilo: str = "orbital") -> bytes:
        tpl_name = STYLES.get(estilo, STYLES["orbital"])
        html = env.get_template(tpl_name).render(**build_context(data, load_skin(skin)))
        page = await self._browser.new_page(viewport={"width": 1280, "height": 720})
        try:
            await page.set_content(html, wait_until="load")
            await page.evaluate("document.fonts.ready")
            return await page.screenshot(type="png")
        finally:
            await page.close()


async def _main(src, dst, skin="lighis_tsmts", estilo="orbital"):
    data = json.loads(Path(src).read_text(encoding="utf-8"))
    for k in ("cover", "avatar"):
        if k in data and isinstance(data[k], str) and not data[k].startswith("data:"):
            data[k] = ROOT / data[k]
    r = ThumbnailRenderer(); await r.start()
    try:
        out_path = Path(dst)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(await r.render(data, skin, estilo))
    finally:
        await r.close()
    print("listo ->", dst)

if __name__ == "__main__":
    asyncio.run(_main(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3] if len(sys.argv) > 3 else "lighis_tsmts",
        sys.argv[4] if len(sys.argv) > 4 else "orbital",
    ))
