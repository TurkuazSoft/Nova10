"""Developer-only deterministic Nova10 SVG companion ICO (Pillow)."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
# Same 256-unit paths/colors as webui/public/assets/nova10.svg.
SIDE = 1024
scale = SIDE / 256
base = Image.new("RGBA", (SIDE, SIDE))
pixels = base.load()
start, end = (11, 38, 61), (8, 127, 134)
for y in range(SIDE):
    for x in range(SIDE):
        t = min(1, max(0, (x + y - 16 * scale) / (480 * scale)))
        pixels[x, y] = (*[round(a + (b-a)*t) for a,b in zip(start,end)],255)
mask = Image.new("L", base.size)
ImageDraw.Draw(mask).rounded_rectangle(tuple(round(v*scale) for v in (8,8,248,248)), radius=round(54*scale),fill=255)
base.putalpha(mask)
points = [(128,35),(150,106),(221,128),(150,150),(128,221),(106,150),(35,128),(106,106)]
ImageDraw.Draw(base).polygon([(round(x*scale),round(y*scale)) for x,y in points],fill=(244,255,255,255))
base = base.resize((256,256),Image.Resampling.LANCZOS)
sizes = [(n,n) for n in (16,20,24,32,40,48,64,128,256)]
base.save(ROOT/"assets/branding/nova10.ico",format="ICO",sizes=sizes)
