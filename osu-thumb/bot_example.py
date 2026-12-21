"""Esqueleto del bot (discord.py). SIN PROBAR contra Discord ni contra la API real.
Variables: DISCORD_TOKEN, OSU_CLIENT_ID, OSU_CLIENT_SECRET.   pip install -r requirements.txt && playwright install chromium
"""
import io, os, asyncio, discord
from pathlib import Path
from discord import app_commands
from osu_api import OsuAPI, OsuAPIError
from render import ThumbnailRenderer

api, renderer = OsuAPI(), ThumbnailRenderer()
SKINS = sorted(p.name for p in (Path(__file__).parent / "skins").iterdir() if (p / "skin.json").exists())
skin_choices = [app_commands.Choice(name=s, value=s) for s in SKINS][:25]


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default()); self.tree = app_commands.CommandTree(self)
    async def setup_hook(self):
        await renderer.start(); await self.tree.sync()

bot = Bot()


async def _send(inter: discord.Interaction, make_data, skin: str):
    await inter.response.defer()  # generar la imagen tarda unos segundos
    try:
        data = await asyncio.to_thread(make_data)  # requests es bloqueante
        png = await renderer.render(data, skin)
    except OsuAPIError as e:
        return await inter.followup.send(str(e))
    except Exception as e:
        return await inter.followup.send(f"No pude generar la miniatura: {e}")
    await inter.followup.send(file=discord.File(io.BytesIO(png), "thumbnail.png"))


@bot.tree.command(name="thumbnail", description="Miniatura de un score por su id")
@app_commands.choices(skin=skin_choices)
async def thumbnail(inter: discord.Interaction, score_id: int, skin: str = "default"):
    await _send(inter, lambda: api.thumbnail_data(score_id), skin)


@bot.tree.command(name="thumbnail_user", description="Miniatura del score reciente, top o de un mapa de un jugador")
@app_commands.choices(skin=skin_choices, tipo=[app_commands.Choice(name="reciente", value="recent"),
                                               app_commands.Choice(name="top", value="best")])
async def thumbnail_user(inter: discord.Interaction, usuario: str, tipo: str = "recent", posicion: int = 1,
                         beatmap_id: int | None = None, skin: str = "default"):
    await _send(inter, lambda: api.thumbnail_data_user(usuario, kind=tipo, index=max(posicion, 1) - 1, beatmap_id=beatmap_id), skin)


bot.run(os.environ["DISCORD_TOKEN"])
