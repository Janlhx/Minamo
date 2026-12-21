"""Genera un cover y un avatar de prueba (no son reales) para probar la plantilla sin API."""
import random
from PIL import Image, ImageDraw, ImageFilter

random.seed(7)

# Cover tipo osu! (1800x500): gradiente rojo/rosa con formas
W, H = 1800, 500
cover = Image.new("RGB", (W, H))
px = cover.load()
for y in range(H):
    for x in range(W):
        t = x / W
        px[x, y] = (int(120 + 90 * (1 - t)), int(20 + 40 * t), int(45 + 70 * t))
layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(layer)
for _ in range(38):
    r = random.randint(30, 190)
    x, y = random.randint(0, W), random.randint(-40, H + 40)
    c = random.choice([(255, 90, 120, 120), (255, 200, 210, 80), (60, 10, 30, 140), (255, 140, 90, 90)])
    d.ellipse((x - r, y - r, x + r, y + r), fill=c)
layer = layer.filter(ImageFilter.GaussianBlur(6))
cover = Image.alpha_composite(cover.convert("RGBA"), layer).convert("RGB")
cover.save("assets/sample_cover.jpg", quality=90)

# Avatar 256x256
av = Image.new("RGB", (256, 256))
p = av.load()
for y in range(256):
    for x in range(256):
        p[x, y] = (int(255 - x * .3), int(140 + y * .2), int(190 + x * .1))
dd = ImageDraw.Draw(av)
dd.ellipse((78, 46, 178, 146), fill=(255, 255, 255))
dd.ellipse((38, 150, 218, 330), fill=(255, 255, 255))
av.save("assets/sample_avatar.png")
print("ok")
