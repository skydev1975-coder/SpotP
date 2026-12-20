"""Draws the SpotP app icon: ui/icon.png and SpotP.ico. Optional: pip install pillow
The design: a bold P whose round part is a record with a blue center "spot" and a play button,
over playlist lines. SpotP = Spot + Playlist."""
import os
from PIL import Image, ImageChops, ImageDraw

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
S = 2048                                   # drawn big, then shrunk, for smooth edges
k = S / 1024
def p(*v): return [x * k for x in v]

# tile: blue, lighter top-left to deeper bottom-right
a, b = (56, 140, 255), (10, 58, 168)
v = Image.linear_gradient("L")                     # 0 at the top, 255 at the bottom
grad = ImageChops.add(v, v.rotate(90), scale=2).resize((S, S), Image.BICUBIC)   # top-left to bottom-right
tile = Image.composite(Image.new("RGBA", (S, S), b + (255,)), Image.new("RGBA", (S, S), a + (255,)), grad)
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle(p(40, 40, 984, 984), radius=210 * k, fill=255)
img.paste(tile, (0, 0), mask)

d = ImageDraw.Draw(img)
white = (255, 255, 255, 255)
cx, cy, r = 560, 430, 250                  # the record = the round part of the P

# playlist lines under the record (drawn first, the P sits on top)
for y, x1 in ((742, 790), (842, 700)):
    d.rounded_rectangle(p(470, y, x1, y + 58), radius=29 * k, fill=(255, 255, 255, 215))

# stem of the P
d.rounded_rectangle(p(250, cy - r + 10, 410, 900), radius=80 * k, fill=white)
# the record
d.ellipse(p(cx - r, cy - r, cx + r, cy + r), fill=white)
groove = (196, 214, 245, 255)
for rr in (205, 165):
    d.ellipse(p(cx - rr, cy - rr, cx + rr, cy + rr), outline=groove, width=int(9 * k))
# the blue center "spot" with a play button
spot = 105
d.ellipse(p(cx - spot, cy - spot, cx + spot, cy + spot), fill=(22, 96, 225, 255))
d.polygon(p(cx - 34, cy - 52, cx - 34, cy + 52, cx + 56, cy), fill=white)

img = img.resize((256, 256), Image.LANCZOS)
img.save("ui/icon.png")
img.save("SpotP.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icon written")
