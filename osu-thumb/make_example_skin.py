"""Crea skins/example con iconos de PRUEBA para verificar que el sistema de skins funciona."""
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path("skins/example"); out.mkdir(parents=True, exist_ok=True)
F = lambda s: ImageFont.truetype("/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf", s)

def icon(name, text, fill, size=256, font=120, shape="circle", txt=(255, 255, 255)):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    box = (8, 8, size - 8, size - 8)
    d.ellipse(box, fill=fill) if shape == "circle" else d.rounded_rectangle(box, 56, fill=fill)
    d.text((size / 2, size / 2), text, font=F(font), fill=txt, anchor="mm")
    im.save(out / name)

# Grades: letras con degradado simple (placeholder)
for key, label, col in [("S", "S", (255, 214, 90, 255)), ("SH", "S", (205, 214, 228, 255))]:
    im = Image.new("RGBA", (420, 420), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.text((210, 210), label, font=F(380), fill=col, anchor="mm"); im.save(out / f"ranking-{key}.png")
icon("mod-hd.png", "HD", (255, 211, 77, 255), shape="round", font=110, txt=(40, 20, 10))
icon("mod-dt.png", "DT", (90, 190, 255, 255), shape="round", font=110, txt=(10, 25, 40))
icon("hit100.png", "100", (80, 200, 110, 255), font=96)
icon("hit50.png", "50", (240, 190, 40, 255), font=110)
icon("hit0.png", "X", (235, 80, 80, 255), font=140)
(out / "skin.json").write_text(json.dumps({
    "name": "example (iconos de prueba)", "accent": "#5ad1ff",
    "grades": {"S": "ranking-S.png", "SH": "ranking-SH.png"},
    "mods": {"HD": "mod-hd.png", "DT": "mod-dt.png"},
    "hits": {"100": "hit100.png", "50": "hit50.png", "miss": "hit0.png"}}, indent=2))
print("ok")
