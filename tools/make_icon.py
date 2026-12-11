"""Draws the SpotP app icon: ui/icon.png and SpotP.ico. Optional: pip install pillow"""
import os
from PIL import Image, ImageDraw

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# tile: Windows-blue, very soft top-to-bottom shade
tile = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(tile)
top, bottom = (25, 134, 217), (0, 95, 184)
for y in range(S):
    t = y / S
    d.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 41, S - 41], radius=210, fill=255)
img.paste(tile, (0, 0), mask)

# glyph: three list lines + a play triangle (a playlist)
g = ImageDraw.Draw(img)
white = (255, 255, 255, 255)
x0, h, r = 250, 92, 46
for i, (y, w) in enumerate([(300, 520), (470, 520), (640, 300)]):
    g.rounded_rectangle([x0, y, x0 + w, y + h], radius=r, fill=white)
tri = [(620, 600), (620, 800), (790, 700)]
g.polygon(tri, fill=white)

img = img.resize((256, 256), Image.LANCZOS)
img.save("ui/icon.png")
img.save("SpotP.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon written")
