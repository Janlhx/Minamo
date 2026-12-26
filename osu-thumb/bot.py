"""Bot de Discord para miniaturas estilo cpol de jugadores colombianos de osu!.

Variables de entorno (o archivo .env en esta carpeta):
  DISCORD_TOKEN       Token del bot de Discord
  OSU_CLIENT_ID       Client ID de tu app OAuth en osu.ppy.sh
  OSU_CLIENT_SECRET   Client Secret de tu app OAuth en osu.ppy.sh
  DISCORD_GUILD_ID    (Opcional) ID de tu servidor de pruebas para sincronizar comandos al instante
  MAX_CONCURRENT_RENDERS (Opcional, defecto: 2) Pestañas máximas de Chromium simultáneas
"""
import asyncio
import io
import os
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

from osu_api import OsuAPI, OsuAPIError
from render import ThumbnailRenderer
from replay_parser import thumbnail_data_from_osr

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parent / ".env")

SKINS = sorted(p.name for p in (ROOT / "skins").iterdir() if p.is_dir() and (p / "skin.json").exists())
SKIN_CHOICES = [app_commands.Choice(name=s, value=s) for s in SKINS][:25]
STYLE_CHOICES = [
    app_commands.Choice(name="orbital (clásico pulido)", value="orbital"),
    app_commands.Choice(name="cpol (editorial)", value="cpol"),
    app_commands.Choice(name="split (panel lateral)", value="split"),
]
MAX_CONCURRENT = max(1, int(os.environ.get("MAX_CONCURRENT_RENDERS", "2")))


class ThumbnailBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.renderer = ThumbnailRenderer()
        self.render_sem = asyncio.Semaphore(MAX_CONCURRENT)
        self.api: OsuAPI | None = None

    async def setup_hook(self):
        self.api = OsuAPI()
        await self.renderer.start()
        raw_guilds = os.environ.get("DISCORD_GUILD_ID", "").strip()
        guild_ids = [g.strip() for g in raw_guilds.split(",") if g.strip().isdigit()]
        if guild_ids:
            for gid in guild_ids:
                guild = discord.Object(id=int(gid))
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
                print(f"Slash commands sincronizados en el servidor {gid}")
        else:
            await self.tree.sync()
            print("Slash commands sincronizados globalmente (puede tardar unos minutos en aparecer)")

    async def close(self):
        try:
            await self.renderer.close()
        except Exception:
            pass
        await super().close()


bot = ThumbnailBot()


def _apply_overrides(data: dict, pp: float | None = None, etiqueta: str | None = None) -> dict:
    if pp is not None:
        data["pp"] = float(pp)
        data["pp_estimated"] = False
    if etiqueta:
        data["badge"] = etiqueta.strip()[:16]
    return data


async def _send_thumbnail(
    inter: discord.Interaction,
    make_data,
    skin: str,
    estilo: str = "orbital",
    pp: float | None = None,
    etiqueta: str | None = None,
    solo_colombia: bool = False,
):
    await inter.response.defer()
    try:
        data = await asyncio.to_thread(make_data)
        data = _apply_overrides(data, pp=pp, etiqueta=etiqueta)

        if solo_colombia:
            cc = (data.get("country_code") or "").upper()
            cname = (data.get("country") or "").lower()
            if cc and cc != "CO" and cname != "colombia":
                return await inter.followup.send(
                    f"Este score es de **{data.get('country') or cc}** ({data['username']}), no de Colombia."
                )

        async with bot.render_sem:
            png = await bot.renderer.render(data, skin, estilo)
    except OsuAPIError as exc:
        return await inter.followup.send(str(exc))
    except Exception as exc:
        return await inter.followup.send(f"No pude generar la miniatura: {exc}")

    safe_user = "".join(c for c in data["username"] if c.isalnum() or c in ("_", "-")) or "osu"
    filename = f"thumb_{safe_user}_{estilo}_{round(float(data.get('pp') or 0))}pp.png"
    await inter.followup.send(file=discord.File(io.BytesIO(png), filename))


@bot.tree.command(name="thumbnail", description="Miniatura desde un ID o link de score de osu!")
@app_commands.describe(
    score="ID numérico o enlace https://osu.ppy.sh/scores/<id>",
    estilo="Diseño de la miniatura",
    skin="Skin a usar para rank, mods y hits",
    pp="Forzar un valor manual de pp (opcional)",
    etiqueta="Texto personalizado en el badge (ej: FC, 1x Miss, CHOKE, SB)",
)
@app_commands.choices(skin=SKIN_CHOICES, estilo=STYLE_CHOICES)
async def cmd_thumbnail(
    inter: discord.Interaction,
    score: str,
    estilo: str = "orbital",
    skin: str = "lighis_tsmts",
    pp: float | None = None,
    etiqueta: str | None = None,
):
    await _send_thumbnail(inter, lambda: bot.api.thumbnail_data(score), skin, estilo=estilo, pp=pp, etiqueta=etiqueta)


@bot.tree.command(name="thumbnail_user", description="Miniatura del score reciente, top o de un mapa de un jugador")
@app_commands.describe(
    usuario="Nombre de usuario en osu!",
    tipo="Tipo de score: reciente o top",
    posicion="Posición en la lista (1 = el más reciente o top #1)",
    beatmap="ID o enlace del beatmap (opcional)",
    estilo="Diseño de la miniatura",
    skin="Skin a usar para rank, mods y hits",
    pp="Forzar un valor manual de pp (opcional)",
    etiqueta="Texto personalizado en el badge (opcional)",
)
@app_commands.choices(
    skin=SKIN_CHOICES,
    estilo=STYLE_CHOICES,
    tipo=[
        app_commands.Choice(name="reciente", value="recent"),
        app_commands.Choice(name="top", value="best"),
    ],
)
async def cmd_thumbnail_user(
    inter: discord.Interaction,
    usuario: str,
    tipo: str = "recent",
    posicion: app_commands.Range[int, 1, 100] = 1,
    beatmap: str | None = None,
    estilo: str = "orbital",
    skin: str = "lighis_tsmts",
    pp: float | None = None,
    etiqueta: str | None = None,
):
    await _send_thumbnail(
        inter,
        lambda: bot.api.thumbnail_data_user(usuario, kind=tipo, index=posicion - 1, beatmap_id=beatmap),
        skin,
        estilo=estilo,
        pp=pp,
        etiqueta=etiqueta,
    )


@bot.tree.command(name="thumbnail_replay", description="Miniatura subiendo un archivo replay (.osr)")
@app_commands.describe(
    replay="Archivo .osr exportado desde osu!",
    estilo="Diseño de la miniatura",
    skin="Skin a usar para rank, mods y hits",
    pp="Forzar un valor manual de pp (opcional)",
    etiqueta="Texto personalizado en el badge (opcional)",
)
@app_commands.choices(skin=SKIN_CHOICES, estilo=STYLE_CHOICES)
async def cmd_thumbnail_replay(
    inter: discord.Interaction,
    replay: discord.Attachment,
    estilo: str = "orbital",
    skin: str = "lighis_tsmts",
    pp: float | None = None,
    etiqueta: str | None = None,
):
    if not replay.filename.lower().endswith(".osr"):
        return await inter.response.send_message("Sube un archivo válido terminado en `.osr`.", ephemeral=True)
    raw = await replay.read()
    await _send_thumbnail(inter, lambda: thumbnail_data_from_osr(raw, bot.api), skin, estilo=estilo, pp=pp, etiqueta=etiqueta)


if __name__ == "__main__":
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Falta DISCORD_TOKEN en el entorno o en .env (copia .env.example a .env).")
    bot.run(token)
