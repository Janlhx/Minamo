# osu! thumbnail prototype

    pip install playwright jinja2 requests pillow && playwright install chromium
    python make_placeholders.py            # cover/avatar de prueba
    python render.py sample_data.json out/sample.png

- `templates/thumbnail.html`: el diseño (todo el estilo vive aquí, edítalo sin tocar Python).
- `render.py`: datos -> PNG 1280x720 (Playwright). `ThumbnailRenderer` mantiene el navegador abierto para el bot.
- `osu_api.py`: score_id -> dict de datos (sin probar contra la API real).
- `bot_example.py`: slash command `/thumbnail score_id:...` con discord.py (sin probar).
- Fuente: Poppins instalada en el sistema. Para el bot, instala la fuente que quieras (p. ej. Torus) donde corra.
- El rincón inferior derecho se deja libre porque YouTube pone ahí la duración del video.

## Skins
`python render.py sample_data.json out/x.png <skin>` usa `skins/<skin>/`. Todo es opcional: lo que no definas usa el estilo propio de la plantilla.

    skins/mi_skin/skin.json
    {
      "accent": "#5ad1ff",
      "grades": { "S": "ranking-S.png", "SH": "ranking-SH.png", "X": "...", "XH": "...", "A": "...", "B": "...", "C": "...", "D": "..." },
      "mods":   { "HD": "selection-mod-hidden.png", "DT": "selection-mod-doubletime.png", "HR": "..." },
      "hits":   { "100": "hit100.png", "50": "hit50.png", "miss": "hit0.png" }
    }

Las rutas son relativas a la carpeta del skin. `skins/example` trae iconos de PRUEBA (`make_example_skin.py`), no son de ninguna skin real.
Antes de usar una skin ajena, revisa que su licencia permita reutilizar los assets.

### Skins reales (.osk)
Un `.osk` es un zip. Copia a `skins/<nombre>/` solo los `ranking-*`, `selection-mod-*` y `hit100-0/hit50-0/hit0-0` (los `hit100.png` suelen venir vacíos de 1x1) y escribe el `skin.json`. Se prefieren los `@2x`.
Los iconos se recortan solos a su parte visible; los rank enormes se quedan con el anillo principal (necesita `numpy` y `scipy`).
Opcional en `skin.json`: `"glow"` fuerza el color del brillo y del arco de accuracy (si no, se usa dorado/plateado según el grade).
`skins/default_reforged` es la skin "Default Reforged" de Aveil: pide permiso a su autora antes de publicar miniaturas con ella.

Opciones extra de `skin.json`: `"keep_ring": true` (el rank de la skin es solo la letra: se mantiene el anillo propio),
`"mod_height"` y `"hit_height"` (alto en px de los iconos de mods y hits; por defecto 84 y 40).
`skins/miketakular` es "Miketakular NM" de TKieen (mismo aviso de permisos que la otra).

### Skin `lazer`
Assets de https://github.com/ppy/osu-resources (grades y hits de la skin clásica + glifos de mods), licencia CC BY-NC 4.0: solo uso no comercial, con atribución (ver `skins/lazer/ATTRIBUTION.txt` y `LICENCE.md`). La marca "osu!"/"ppy" no está cubierta.
Argon y Triangles se dibujan por código en el juego, no son imágenes en ese repo.
Opciones nuevas de `skin.json`: `"mod_glyphs"` (iconos sueltos que se dibujan dentro de un badge de color propio) y `"mod_colors"` (color del badge por mod).

## Bot de Discord (`bot.py`)
1. Copia `.env.example` a `.env` y llena `DISCORD_TOKEN`, `OSU_CLIENT_ID` y `OSU_CLIENT_SECRET` (opcional: `DISCORD_GUILD_ID` para sincronizar slash commands al instante en tu servidor de pruebas).
2. `pip install -r requirements.txt && playwright install chromium`
3. `python bot.py`

Comandos disponibles:
- `/thumbnail score:<id o link> [skin] [pp] [etiqueta]`
- `/thumbnail_user usuario:<nombre> [tipo: reciente|top] [posicion] [beatmap] [skin] [pp] [etiqueta]`
- `/thumbnail_replay replay:<archivo .osr> [skin] [pp] [etiqueta]` (calcula pp/SR con `rosu-pp-py`)

## Probar con la API real (en tu PC)
1. osu.ppy.sh -> Configuración -> OAuth -> "Nueva aplicación OAuth" (callback: http://localhost). Copia Client ID y Secret.
2. `pip install -r requirements.txt && playwright install chromium`
3. Define `OSU_CLIENT_ID` y `OSU_CLIENT_SECRET` y corre `python try_api.py --user TuNombre --skin lazer --dump`
   (ver opciones en el encabezado de `try_api.py`). `test_osu_api_offline.py` prueba la lectura con datos simulados, sin red.
