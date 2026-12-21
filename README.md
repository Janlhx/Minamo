# Minamo

Bot de Discord para generar miniaturas (1280x720) de replays y scores de **osu! standard** con enfoque en jugadores de **Colombia**.

Renderiza con HTML/CSS + Playwright (Chromium) y obtiene datos en tiempo real desde la API v2 de osu! (con soporte para archivos `.osr` y cálculo de pp/estrellas con `rosu-pp-py`).

## Características

- **3 estilos de miniatura** (`estilo`):
  - `orbital` *(por defecto)*: aro central con órbitas circulares, cápsulas oscuras para mods/acc/combo y barra compacta de hits (`100 / 50 / miss`).
  - `cpol`: diseño editorial con fondo protagonista, barra tricolor de Colombia y stats en bloque.
  - `split`: artwork limpio a la izquierda y panel de estadísticas a la derecha.
- **Skin por defecto (`lighis_tsmts`)**: rangos dorados (`S`, `X`, `A`, `B`, `C`, `D`) y plateados limpios (`SH`, `XH`) combinados con cápsulas oscuras estilo `NM` para los mods.
- **Identidad Colombia**: bandera SVG junto al rank nacional (`#N en Colombia`) y fallback automático a `#global` si no hay rank nacional.
- **Fondo real 16:9**: descarga `raw.jpg` / `fullsize.jpg` del beatmap (fallback a `cover@2x`).
- **Badges automáticos**: `FC`, `1x Miss`, `SB` o texto personalizado mediante `etiqueta`.
- **Soporte para scores sin pp oficial**: estima con `rosu-pp-py` (`~XXXpp`) o permite forzarlo manualmente.
- **Replays `.osr`**: lectura directa con `osrparse`.

## Requisitos

- Python 3.10+
- Dependencias en `osu-thumb/requirements.txt` y Chromium de Playwright:

```bash
pip install -r osu-thumb/requirements.txt
playwright install chromium
```

## Configuración

Copia `osu-thumb/.env.example` a `.env` (en la raíz de `Minamo/` o dentro de `osu-thumb/`) y completa tus credenciales:

```env
DISCORD_TOKEN=tu_token_de_discord
OSU_CLIENT_ID=tu_client_id
OSU_CLIENT_SECRET=tu_client_secret

# Opcional: sincroniza los slash commands al instante en tu servidor de pruebas
DISCORD_GUILD_ID=

# Opcional: pestañas máximas de Chromium en paralelo
MAX_CONCURRENT_RENDERS=2
```

> Nunca subas `.env` al repositorio (ya está ignorado en `.gitignore`).

## Uso

```bash
python osu-thumb/bot.py
```

### Comandos en Discord

- `/thumbnail score:<id o link> [estilo] [skin] [pp] [etiqueta]`
- `/thumbnail_user usuario:<nombre> [tipo: reciente|top] [posicion] [beatmap] [estilo] [skin] [pp] [etiqueta]`
- `/thumbnail_replay replay:<archivo .osr> [estilo] [skin] [pp] [etiqueta]`

## Estructura

```text
Minamo/
├── .gitignore
├── README.md
└── osu-thumb/
    ├── bot.py                 # Bot de Discord (slash commands + semáforo Chromium)
    ├── osu_api.py             # Cliente osu! API v2 + parseo de URLs + descarga de BG real
    ├── replay_parser.py       # Parser .osr (osrparse) y cálculo de pp (rosu-pp-py)
    ├── render.py              # Render HTML -> PNG 1280x720 (Playwright + Jinja2)
    ├── templates/
    │   ├── thumbnail.html     # Estilo orbital (por defecto)
    │   ├── cpol.html          # Estilo cpol editorial
    │   └── split.html         # Estilo panel lateral
    ├── skins/                 # Skins y presets (lighis_tsmts por defecto)
    └── test_osu_api_offline.py
```

## Pruebas sin red

```bash
python osu-thumb/test_osu_api_offline.py
```

## Notas de licencias

Los assets dentro de `osu-thumb/skins/` pertenecen a sus respectivos autores (`lighis_tsmts`, `default_reforged`, `miketakular` y `lazer` bajo CC BY-NC 4.0). Revisa permisos y atribución antes de publicar o monetizar contenido con ellos.
