"""Draw the map's custom shape icons into icons/ (128 x 128 PNG, transparent).

Game-map style. Tableau shows custom shapes at a fixed screen size, so they keep their size at every zoom.
- factory.png      TRIC project: black factory on a white badge, black ring
- house.png        town: black house on a smaller white badge
- crash_purple.png fatal crash on a road into TRIC: car + roadside-memorial cross, white badge, purple ring
- crash_gray.png   other fatal crash: same, gray, smaller
- cluster_s/m/l    all reported crashes on a ~2 km stretch in one year: two cars colliding on a navy rounded tag,
                   count bubble 1+ / 10+ / 30+ in the corner
- none.png         transparent (road rows on the icon layer)
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "icons"
OUT.mkdir(exist_ok=True)
S, K = 128, 4  # final size, supersampling factor
N = S * K
BLACK, WHITE = (20, 20, 20, 255), (255, 255, 255, 255)
PURPLE, GRAY, NAVY = (91, 42, 134, 255), (120, 127, 137, 255), (27, 58, 92, 255)


def font(px):
    try:
        return ImageFont.truetype("arialbd.ttf", int(px))
    except OSError:
        return ImageFont.load_default()


def shadowed(shape_fn):
    """Draw shape_fn(draw) twice: blurred black shadow, then the real thing."""
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    sh = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    shape_fn(ImageDraw.Draw(sh), shadow=True)
    sh = sh.transform(sh.size, Image.AFFINE, (1, 0, 0, 0, 1, -N // 40)).filter(ImageFilter.GaussianBlur(N // 50))
    img = Image.alpha_composite(img, sh)
    shape_fn(ImageDraw.Draw(img), shadow=False)
    return img


def disc(ring, scale):
    r = int(N * 0.42 * scale)
    c = N // 2

    def f(d, shadow):
        d.ellipse([c - r, c - r, c + r, c + r], fill=(0, 0, 0, 110) if shadow else WHITE,
                  outline=None if shadow else ring, width=max(1, int(r * 0.16)))
    return shadowed(f), c, r


def save(img, name):
    img.resize((S, S), Image.LANCZOS).save(OUT / name)


def car(d, cx, cy, w, col, angle_flip=False, glass=WHITE):
    """Side-view car centred at (cx, cy), width w. Body, cabin, two wheels."""
    h = w * 0.32
    sgn = -1 if angle_flip else 1
    body = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    d.rounded_rectangle(body, radius=h * 0.35, fill=col)
    cab = [(cx - w * 0.28, cy - h / 2), (cx - w * 0.16, cy - h * 1.25), (cx + w * 0.18, cy - h * 1.25), (cx + w * 0.32, cy - h / 2)]
    if angle_flip:
        cab = [(2 * cx - x, y) for x, y in cab]
    d.polygon(cab, fill=col)
    win = [(cx - w * 0.2, cy - h * 0.55), (cx - w * 0.12, cy - h * 1.08), (cx + w * 0.14, cy - h * 1.08), (cx + w * 0.24, cy - h * 0.55)]
    if angle_flip:
        win = [(2 * cx - x, y) for x, y in win]
    d.polygon(win, fill=glass)
    for wx in (cx - w * 0.28, cx + w * 0.28):
        rr = h * 0.42
        d.ellipse([wx - rr, cy + h * 0.25 - rr, wx + rr, cy + h * 0.25 + rr], fill=col, outline=glass, width=max(1, int(rr * 0.35)))


def spark(d, cx, cy, r, col):
    import math
    pts = []
    for i in range(16):
        rr = r if i % 2 == 0 else r * 0.45
        a = math.pi * i / 8 - math.pi / 2
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=col)


# ---- TRIC project and town ----------------------------------------------------
def factory():
    img, c, r = disc(BLACK, 1.0)
    d = ImageDraw.Draw(img)
    s = r * 1.15
    P = lambda pts: [(c - s / 2 + x * s, c - s / 2 + y * s) for x, y in pts]
    d.polygon(P([(0.05, 0.95), (0.95, 0.95), (0.95, 0.42), (0.72, 0.58), (0.72, 0.42), (0.5, 0.58), (0.5, 0.42),
                 (0.28, 0.58), (0.28, 0.08), (0.12, 0.08), (0.12, 0.58), (0.05, 0.58)]), fill=BLACK)
    for x in (0.38, 0.6, 0.82):
        a, b = P([(x - 0.06, 0.7), (x + 0.06, 0.84)])
        d.rectangle([a, b], fill=WHITE)
    save(img, "factory.png")


def house():
    img, c, r = disc(BLACK, 0.8)
    d = ImageDraw.Draw(img)
    s = r * 1.15 * 0.8
    P = lambda pts: [(c - s / 2 + x * s, c - s / 2 + y * s) for x, y in pts]
    d.polygon(P([(0.1, 0.95), (0.9, 0.95), (0.9, 0.5), (0.5, 0.1), (0.1, 0.5)]), fill=BLACK)
    a, b = P([(0.42, 0.65), (0.58, 0.95)])
    d.rectangle([a, b], fill=WHITE)
    save(img, "house.png")


# ---- fatal crash: car + roadside-memorial cross ------------------------------------
def fatal(name, col, scale):
    img, c, r = disc(col, scale)
    d = ImageDraw.Draw(img)
    car(d, c, c + r * 0.32, r * 1.25, col)
    # cross above the car
    cw, ch = r * 0.13, r * 0.62
    top = c - r * 0.72
    d.rectangle([c - cw / 2, top, c + cw / 2, top + ch], fill=col)
    d.rectangle([c - ch * 0.36, top + ch * 0.22, c + ch * 0.36, top + ch * 0.22 + cw], fill=col)
    save(img, name)


def fatal_badge(d, c, half):
    """Purple disc with a white memorial cross, top-left: this stretch had a fatal crash that year."""
    br = half * 0.46
    bx, by = c - half * 0.72, c - half * 0.72
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=PURPLE, outline=WHITE, width=max(1, int(br * 0.16)))
    cw, ch = br * 0.24, br * 1.15
    d.rectangle([bx - cw / 2, by - ch / 2, bx + cw / 2, by + ch / 2], fill=WHITE)
    d.rectangle([bx - ch * 0.36, by - ch * 0.22, bx + ch * 0.36, by - ch * 0.22 + cw], fill=WHITE)


# ---- all reported crashes: two cars colliding, count bubble ----------------------------
def count_tag(name, text, scale, fatal_mark=False):
    half = int(N * 0.42 * scale)
    c = N // 2

    def tag(d, shadow):
        d.rounded_rectangle([c - half, c - half, c + half, c + half], radius=half // 3,
                            fill=(0, 0, 0, 110) if shadow else NAVY, outline=None if shadow else WHITE,
                            width=max(1, int(half * 0.1)))
    img = shadowed(tag)
    d = ImageDraw.Draw(img)
    w = half * 0.95
    car(d, c - w * 0.42, c + half * 0.12, w * 0.8, WHITE, glass=NAVY)
    car(d, c + w * 0.42, c + half * 0.12, w * 0.8, WHITE, angle_flip=True, glass=NAVY)
    spark(d, c, c - half * 0.18, half * 0.26, (255, 196, 0, 255))
    # count bubble, top-right
    if text:
        br = half * 0.42
        bx, by = c + half * 0.72, c - half * 0.72
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=WHITE, outline=NAVY, width=max(1, int(br * 0.15)))
        d.text((bx, by), text, fill=NAVY, font=font(br * (1.05 if len(text) <= 2 else 0.8)), anchor="mm")
    if fatal_mark:
        fatal_badge(d, c, half)
    save(img, name)


factory()
house()
fatal("crash_purple.png", PURPLE, 1.0)
fatal("crash_gray.png", GRAY, 1.0)
count_tag("cluster_s.png", "1+", 0.76)
count_tag("cluster_m.png", "10+", 0.88)
count_tag("cluster_l.png", "30+", 1.0)
count_tag("cluster_s_f.png", "1+", 0.76, True)
count_tag("cluster_m_f.png", "10+", 0.88, True)
count_tag("cluster_l_f.png", "30+", 1.0, True)
# one size for all (owner): no count bubble, the tooltip gives the numbers
count_tag("cluster.png", None, 1.0)
count_tag("cluster_f.png", None, 1.0, True)
# estimated I-80 crash tags (2010-2020, from NDOT stretch totals): white tag, navy outline, navy cars, "~" count
def est_tag(name, text, scale, fatal_mark=False):
    half = int(N * 0.42 * scale)
    c = N // 2

    def tag(d, shadow):
        d.rounded_rectangle([c - half, c - half, c + half, c + half], radius=half // 3,
                            fill=(0, 0, 0, 90) if shadow else WHITE, outline=None if shadow else NAVY,
                            width=max(1, int(half * 0.12)))
    img = shadowed(tag)
    d = ImageDraw.Draw(img)
    w = half * 0.95
    car(d, c - w * 0.42, c + half * 0.12, w * 0.8, NAVY, glass=WHITE)
    car(d, c + w * 0.42, c + half * 0.12, w * 0.8, NAVY, angle_flip=True, glass=WHITE)
    spark(d, c, c - half * 0.18, half * 0.26, (255, 196, 0, 255))
    if text:
        br = half * 0.46
        bx, by = c + half * 0.72, c - half * 0.72
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=NAVY, outline=WHITE, width=max(1, int(br * 0.15)))
        d.text((bx, by), text, fill=WHITE, font=font(br * (0.95 if len(text) <= 3 else 0.72)), anchor="mm")
    if fatal_mark:
        fatal_badge(d, c, half)
    save(img, name)


est_tag("est_s.png", "~1+", 0.76)
est_tag("est_m.png", "~10+", 0.88)
est_tag("est_l.png", "~30+", 1.0)
est_tag("est_s_f.png", "~1+", 0.76, True)
est_tag("est_m_f.png", "~10+", 0.88, True)
est_tag("est_l_f.png", "~30+", 1.0, True)
est_tag("est.png", None, 1.0)
est_tag("est_f.png", None, 1.0, True)
# ---- year number line (owner: the year picker should look like a number line) -------------------------
# Each year is one square shape drawn wider than its column, so neighbouring shapes overlap and the
# horizontal line reads as one continuous line; a tick in the middle, a navy knob for the year shown.
ORANGE_CONE = (240, 120, 30, 255)


def cone():
    """I-80 widening starts: orange traffic cone on a white badge."""
    img, c, r = disc(BLACK, 1.0)
    d = ImageDraw.Draw(img)
    top, bot = c - r * 0.62, c + r * 0.42
    d.polygon([(c - r * 0.1, top), (c + r * 0.1, top), (c + r * 0.38, bot), (c - r * 0.38, bot)], fill=ORANGE_CONE)
    for f in (0.35, 0.65):  # white stripes
        y = top + (bot - top) * f
        hw = r * (0.1 + 0.28 * f)
        d.rectangle([c - hw, y - r * 0.06, c + hw, y + r * 0.06], fill=WHITE)
    d.rectangle([c - r * 0.55, bot, c + r * 0.55, bot + r * 0.14], fill=ORANGE_CONE)
    save(img, "cone.png")


def done():
    """I-80 widening done: navy check mark on a white badge."""
    img, c, r = disc(NAVY, 1.0)
    d = ImageDraw.Draw(img)
    w = int(r * 0.22)
    d.line([(c - r * 0.48, c + r * 0.02), (c - r * 0.12, c + r * 0.38), (c + r * 0.52, c - r * 0.36)], fill=NAVY, width=w, joint="curve")
    save(img, "done.png")


cone()
done()

# ---- year number line (owner: the year picker should look like a number line) -------------------------
# Each year is one square shape drawn wider than its column, so neighbouring shapes overlap and the
# horizontal line reads as one continuous line; a tick in the middle, a navy knob for the year shown.
# symbol: a badge just BELOW the line (factory = TRIC project, cone = widening starts, done = widening finished)
def timeline(name, line_col, tick_col, knob=False, symbol=None, dashed=False):
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, lw = N // 2, max(2, N // 80)  # owner: thinner
    if dashed:  # owner: after 2032 the line steps every 5 years: dotted, drawn only near the tick so overlapping
        r = max(2, N // 70)  # neighbours can't fill the gaps back in
        for dx in (-0.36, -0.24, 0.24, 0.36):
            x = c + dx * N
            d.ellipse([x - r, c - r, x + r, c + r], fill=line_col)
    else:
        d.rectangle([0, c - lw, N, c + lw], fill=line_col)
    th = N * 0.08  # owner: shorter ticks
    d.rectangle([c - lw, c - th, c + lw, c + th], fill=tick_col)
    if knob:
        r = N * 0.09  # owner: smaller dot (10% smaller again)
        d.ellipse([c - r, c - r, c + r, c + r], fill=NAVY, outline=WHITE, width=max(2, N // 90))
    if symbol:  # owner: just below the line, clear of it (neighbouring lines can't cover it)
        fs = int(N * 0.24)
        sym = Image.open(OUT / f"{symbol}.png").convert("RGBA").resize((fs, fs), Image.LANCZOS)
        img.alpha_composite(sym, (c - fs // 2, int(c + lw * 2)))
    save(img, name)


LINE, TICK = (140, 150, 163, 255), (90, 100, 115, 255)
LINE_FC, TICK_FC = (200, 206, 214, 255), (170, 178, 190, 255)
timeline("tl_tick.png", LINE, TICK)
timeline("tl_tick_fc.png", LINE_FC, TICK_FC)
timeline("tl_knob.png", LINE, TICK, knob=True)
timeline("tl_fc5.png", LINE_FC, TICK_FC, dashed=True)       # 2035-2050: every 5 years
timeline("tl_knob5.png", LINE_FC, TICK_FC, knob=True, dashed=True)
for code, sym in (("p", "factory"), ("ws", "cone"), ("wd", "done")):
    timeline(f"tl_tick_{code}.png", LINE, TICK, symbol=sym)
    timeline(f"tl_fc_{code}.png", LINE_FC, TICK_FC, symbol=sym)
    timeline(f"tl_knob_{code}.png", LINE, TICK, knob=True, symbol=sym)

# ---- option picker radio buttons (owner: pick an option above the map) -------------------------------------
def radio(name, on):
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c, r = N // 2, N * 0.34
    d.ellipse([c - r, c - r, c + r, c + r], fill=WHITE, outline=NAVY if on else (150, 158, 170, 255), width=int(N * 0.06))
    if on:
        r2 = r * 0.55
        d.ellipse([c - r2, c - r2, c + r2, c + r2], fill=NAVY)
    save(img, name)


radio("radio_on.png", True)
radio("radio_off.png", False)

Image.new("RGBA", (S, S), (0, 0, 0, 0)).save(OUT / "none.png")
# preview sheet on a map-like background
names = ["factory.png", "house.png", "crash_purple.png", "crash_gray.png", "cluster_s.png", "cluster_m.png", "cluster_l.png",
         "est_s.png", "est_m.png", "est_l.png", "cluster.png", "cluster_f.png", "est.png", "est_f.png", "tl_tick.png", "tl_knob.png", "tl_tick_fc.png"]
sheet = Image.new("RGBA", (len(names) * 140 + 20, 160), (233, 229, 220, 255))
for i, n in enumerate(names):
    sheet.alpha_composite(Image.open(OUT / n), (10 + i * 140, 16))
sheet.save(HERE / "icons_preview.png")
print("icons done")
