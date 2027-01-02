"""Contact sheet: each icon at 192px, as a maskable circle, and at real 32/16px favicon size."""
import glob, os, re, sys
pat, outname, cols = sys.argv[1], sys.argv[2], int(sys.argv[3])
from PIL import Image, ImageDraw, ImageFont
here = os.path.dirname(os.path.abspath(__file__))
names = sorted(n for n in (os.path.basename(p)[:-8] for p in glob.glob(os.path.join(here, "png", "*-512.png"))) if re.match(pat, n))
font = ImageFont.truetype(next(iter(glob.glob("/usr/share/fonts/**/NotoSans-Bold.ttf", recursive=True)
                                    + glob.glob("/usr/share/fonts/**/DejaVuSans-Bold.ttf", recursive=True))), 18)
cw, ch = 360, 300
rows = (len(names) + cols - 1) // cols
sheet = Image.new("RGB", (cw * cols + 40, ch * rows + 40), "#1d2127")
d = ImageDraw.Draw(sheet)
for i, n in enumerate(names):
    x, y = 20 + (i % cols) * cw, 20 + (i // cols) * ch
    src = Image.open(os.path.join(here, "png", n + "-512.png")).convert("RGBA")
    big = src.resize((192, 192), Image.LANCZOS)
    m = Image.new("L", (192, 192), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, 191, 191), 40, fill=255)
    sheet.paste(big, (x, y + 30), m)
    circ = src.resize((96, 96), Image.LANCZOS)
    m = Image.new("L", (96, 96), 0); ImageDraw.Draw(m).ellipse((0, 0, 95, 95), fill=255)
    sheet.paste(circ, (x + 208, y + 30), m)
    sheet.paste(src.resize((32, 32), Image.LANCZOS), (x + 208, y + 150))
    sheet.paste(src.resize((16, 16), Image.LANCZOS), (x + 256, y + 158))
    d.text((x, y), f"{i+1:02d}  {n}", fill="#e6edf3", font=font)
sheet.save(os.path.join(here, outname))
print("sheet", sheet.size)
