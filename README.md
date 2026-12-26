# Minamo

Generador de **miniaturas (1920×1080)** e **intro animada orbital (60 fps)** para replays y scores de **osu! standard**, diseñado para integrarse fácilmente en bots de Discord o en cualquier otro proyecto.

Incluye:
- Bot de Discord (`osu-thumb/bot.py`) con slash commands.
- Motor reutilizable de render HTML/CSS → PNG (`osu-thumb/render.py`, Playwright + Jinja2).
- Cliente ligero de osu! API v2 (`osu-thumb/osu_api.py`) con descarga del background real 16:9.
- Parser de replays `.osr` y cálculo de pp/estrellas (`osu-thumb/replay_parser.py`, `osrparse` + `rosu-pp-py`).
- Generador de intro animada orbital para superponer sobre renders de `danser` (`osu-thumb/intro_render.py`).

---

## Instalación rápida

```bash
pip install -r osu-thumb/requirements.txt
playwright install chromium
```

Copia `osu-thumb/.env.example` a `.env` (en la raíz de `Minamo/` o dentro de `osu-thumb/`):

```env
DISCORD_TOKEN=tu_token_de_discord
OSU_CLIENT_ID=tu_client_id
OSU_CLIENT_SECRET=tu_client_secret

# Opcional: IDs separados por coma para sincronizar al instante (vacío = global)
DISCORD_GUILD_ID=

# Opcional: pestañas máximas de Chromium en paralelo
MAX_CONCURRENT_RENDERS=2

# Opcional: intro animada con danser (intro_render.py / render_intro.bat)
DANSER_DIR=C:/ruta/a/tu/danser
DANSER_PROFILE=
DANSER_VIDEOS_DIR=
INTRO_FREEZE_START=false
```

> Nunca subas `.env` al repositorio (ya está ignorado en `.gitignore`).

---

## Uso del bot de Discord

```bash
python osu-thumb/bot.py
```

Comandos:
- `/thumbnail score:<id o link> [estilo] [skin] [pp] [etiqueta]`
- `/thumbnail_user usuario:<nombre> [tipo: reciente|top] [posicion] [beatmap] [estilo] [skin] [pp] [etiqueta]`
- `/thumbnail_replay replay:<archivo .osr> [estilo] [skin] [pp] [etiqueta]`

Estilos disponibles (`estilo`):
- `orbital` *(por defecto)*: aro central con órbitas circulares, cápsulas oscuras para mods/acc/combo, puntos de color para hits (`100 / 50 / miss`), bandera + `#rank` y resolución **1920×1080** (`~1.5 MB`, apto para YouTube).
- `cpol`: diseño editorial con fondo protagonista y barra tricolor de Colombia.
- `split`: artwork limpio a la izquierda y panel de estadísticas a la derecha.

---

## Uso modular en otros proyectos

Todos los módulos dentro de `osu-thumb/` se pueden importar de forma independiente sin levantar el bot de Discord.

### 1. Generar una miniatura PNG desde tus propios datos

```python
import asyncio
from pathlib import Path
from render import ThumbnailRenderer

data = {
    # Requeridos
    "title": "Kimi no Shiranai Monogatari",
    "artist": "supercell",
    "diff_name": "Celestial",
    "mapper": "monstrata",
    "stars": 7.26,
    "accuracy": 99.16,
    "rank": "S",          # X, XH, S, SH, A, B, C, D
    "fc": True,
    "n100": 15,
    "n50": 0,
    "nmiss": 0,
    "username": "Naylicia",
    "cover": Path("cover.jpg"),   # Path, bytes o data URI
    "avatar": Path("avatar.png"), # Path, bytes o data URI

    # Opcionales
    "pp": 582,                    # float/int o None (muestra "SIN PP")
    "pp_estimated": False,        # True muestra "~582pp"
    "combo": 1180,
    "max_combo": 1180,            # si se incluye y nmiss==0 y combo < max_combo-5 -> "SB"
    "mods": ["HD", "DT"],         # vacío -> muestra "NM"
    "country": "Colombia",
    "country_code": "CO",         # "CO" activa la bandera SVG de Colombia
    "country_rank": 16,           # > 0 muestra bandera + "#16"
    "global_rank": 1520,          # fallback si country_rank es 0
    "badge": None,                # texto manual opcional (ej: "CHOKE", "1x SB")
}

async def main():
    renderer = ThumbnailRenderer()
    await renderer.start()
    try:
        png_bytes = await renderer.render(data, skin="lighis_tsmts", estilo="orbital", scale=1.5)
        Path("thumb.png").write_bytes(png_bytes)
    finally:
        await renderer.close()

asyncio.run(main())
```

### 2. Obtener datos desde osu! API v2

```python
from osu_api import OsuAPI

api = OsuAPI()  # lee OSU_CLIENT_ID y OSU_CLIENT_SECRET del entorno
data = api.thumbnail_data("https://osu.ppy.sh/scores/1234567890")
# o por usuario:
data = api.thumbnail_data_user("Litxe", kind="recent", index=0)
```

Características clave de `osu_api.py`:
- `requests.Session()` + `threading.Lock` para refrescar el token OAuth en concurrencia.
- `parse_score_id()` y `parse_beatmap_id()` aceptan IDs numéricos o URLs de `osu.ppy.sh`.
- `_fetch_beatmap_bg()` descarga el background real 16:9 (`raw.jpg` / `fullsize.jpg`) con fallback a `cover@2x`.
- Si `pp` viene `null` (unranked/loved/viejo), estima con `rosu-pp-py` y marca `pp_estimated=True`.

### 3. Leer replays `.osr` y calcular pp / estrellas

```python
from pathlib import Path
from osu_api import OsuAPI
from replay_parser import parse_osr_bytes, calc_pp_with_rosu, thumbnail_data_from_osr

raw = Path("replay.osr").read_bytes()
meta = parse_osr_bytes(raw)             # solo osu! standard, sin red
data = thumbnail_data_from_osr(raw, OsuAPI())  # dict listo para render.py
```

### 4. Intro animada orbital con `danser`

Arrastra uno o varios `.osr` sobre `osu-thumb/render_intro.bat`, o por CLI:

```bash
# Render completo (danser + intro 4.6s @ 60fps + ffmpeg)
python osu-thumb/intro_render.py "ruta/replay.osr"

# Solo previsualizar los 2 actos en PNG (sin danser)
python osu-thumb/intro_render.py "ruta/replay.osr" --preview
```

El video final queda junto al replay como `<nombre>_minamo_intro.mp4`.

---

## Contrato de skins (`osu-thumb/skins/<nombre>/skin.json`)

Todo es opcional; lo que no se defina usa el estilo propio de la plantilla:

```json
{
  "name": "Mi Skin",
  "accent": "#f2c97d",
  "glow": "#f2c97d",
  "keep_ring": true,
  "grades": { "S": "gold-ranking-S@2x.png", "SH": "clean-ranking-SH@2x.png" },
  "mods": { "HD": "selection-mod-hidden@2x.png" },
  "hits": { "100": "hit100@2x.png" }
}
```

Por defecto se usa **`lighis_tsmts`** (solo rangos dorados/plateados; mods en cápsulas oscuras estilo `NM`).

---

## Estructura

```text
Minamo/
├── .gitignore
├── README.md
└── osu-thumb/
    ├── bot.py                 # Bot de Discord (slash commands + semáforo Chromium)
    ├── osu_api.py             # Cliente osu! API v2 + parseo de URLs + descarga BG 16:9
    ├── replay_parser.py       # Parser .osr (osrparse) y cálculo de pp (rosu-pp-py)
    ├── render.py              # Render HTML -> PNG 1920x1080 (Playwright + Jinja2)
    ├── intro_render.py        # Intro orbital 60fps + overlay con danser/ffmpeg
    ├── render_intro.bat       # Arrastrar y soltar .osr en Windows
    ├── templates/
    │   ├── thumbnail.html     # Estilo orbital (por defecto)
    │   ├── cpol.html          # Estilo cpol editorial
    │   ├── split.html         # Estilo panel lateral
    │   └── intro_orbital.html # Intro animada (Acto 1 Jugador -> Acto 2 Mapa)
    ├── skins/                 # Skins y presets (lighis_tsmts por defecto)
    └── test_osu_api_offline.py
```

---

## Pruebas sin red

```bash
python osu-thumb/test_osu_api_offline.py
```

## Notas de licencias

Los assets dentro de `osu-thumb/skins/` pertenecen a sus respectivos autores:
- `lazer`: assets de `ppy/osu-resources` bajo **CC BY-NC 4.0** (requiere atribución y uso no comercial).
- `lighis_tsmts`, `default_reforged`, `miketakular`: skins de la comunidad; revisa permisos/atribución antes de redistribuir o monetizar.
- `default`: 100% CSS/SVG propio, libre de assets de terceros.
