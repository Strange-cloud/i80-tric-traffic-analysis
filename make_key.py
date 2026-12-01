"""Draw the map key (icons/map_key.png) from the real map icons, so the key matches the map exactly.

Replaces Tableau's auto colour legend, which listed every Type value as a plain colour square.
Drawn at 2x (1280 x 232) and shown scaled into the 640 x 116 legend zone under the map. Run after make_icons.py.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ICONS = HERE / "icons"
X = 2  # draw at 2x for a sharp image
W, H = 640 * X, 116 * X
T1, T3 = (31, 35, 40, 255), (110, 119, 129, 255)
GREEN, YELLOW, RED = (26, 152, 80, 255), (244, 196, 48, 255), (215, 48, 39, 255)


def font(px, bold=False):
    for name in (("segoeuib.ttf", "arialbd.ttf") if bold else ("segoeui.ttf", "arial.ttf")):
        try:
            return ImageFont.truetype(name, int(px * X))
        except OSError:
            pass
    return ImageFont.load_default()


HEAD, BODY, SMALL = font(10.5, True), font(10), font(8.5)
img = Image.new("RGBA", (W, H), (255, 255, 255, 255))  # card colour
d = ImageDraw.Draw(img)


def icon(name, x, y, size):
    im = Image.open(ICONS / name).convert("RGBA").resize((int(size * X), int(size * X)), Image.LANCZOS)
    img.alpha_composite(im, (int(x * X), int(y * X)))


def text(x, y, s, f=BODY, col=T1):
    d.text((x * X, y * X), s, font=f, fill=col)


def heading(x, s):
    text(x, 2, s.upper(), HEAD, T3)


ROW = [22, 46, 70, 94]  # row tops (1x)

# 1. traffic lines
heading(0, "Traffic vs road capacity")
for (col, label), top in zip([(GREEN, "Under 60%"), (YELLOW, "60–85% (busy)"), (RED, "Over 85% (near full)")], ROW):
    d.rounded_rectangle((0, (top + 6) * X, 26 * X, (top + 10) * X), radius=2 * X, fill=col)
    text(34, top, label)

# 2. crashes
cx = 164
heading(cx, "Crashes per route or town, per year")
icon("cluster.png", cx - 2, ROW[0] - 4, 22)
text(cx + 26, ROW[0], "Reported crashes that year (2021–25)")
icon("est.png", cx - 2, ROW[1] - 4, 22)
text(cx + 26, ROW[1], "Estimated (2010–20) or forecast (2026+)")
icon("cluster_f.png", cx - 2, ROW[2] - 4, 22)
icon("est_f.png", cx + 18, ROW[2] - 4, 22)
text(cx + 46, ROW[2], "Purple cross: at least one fatal crash")
icon("crash_purple.png", cx - 2, ROW[3] - 4, 22)
icon("crash_gray.png", cx + 18, ROW[3] - 4, 22)
text(cx + 46, ROW[3], "Fatal crash only (road into TRIC / nearby)")

# 3. places
px = 530
heading(px, "Places")
icon("house.png", px - 2, ROW[0] - 4, 22)
text(px + 26, ROW[0], "Town")
icon("factory.png", px - 2, ROW[1] - 4, 22)
text(px + 26, ROW[1], "TRIC project")
text(px, ROW[2] + 2, "Hover any icon", SMALL, T3)
text(px, ROW[2] + 15, "or line for details", SMALL, T3)

img.save(ICONS / "map_key.png")
print("wrote icons/map_key.png")
