#!/usr/bin/env python3
"""make_cards.py - day 02 cards: hook s01a/s01b, steps s02-s05 (--active N), outro s06.

Local and free: Pillow + Tajawal (+ libraqm for Arabic shaping/RTL).
Every size and position is relative to the frame height/width, so the same
script re-renders the cards at any rung of the quality ladder at no cost:

    python3 make_cards.py                      # 1920x1080 (default)
    python3 make_cards.py --size 3840x2160     # 4K
    python3 make_cards.py --size 960x540 --out /tmp/preview
    python3 make_cards.py --active 3            # only the step-3 card (s04)

Scenes with a vt.py `title` (s02-s05) carry NO text: icon + progress nodes only,
kept above y 0.58H (vt.py lower panel ~0.60-0.76H, captions > 0.87H).

For each text it prints the bbox, its distance from the 10% safe margin, and
the WCAG contrast ratio of the text colour against the real background pixels
under the bbox (worst pixel and mean). Exit code 1 if any check fails.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, features

HERE = Path(__file__).resolve().parent
FONTS = HERE.parents[2] / "assets" / "fonts"     # video-team/assets/fonts

# brand (day01 identity, reused day02) - the only three colours allowed
BG = "#0F1B2D"       # deep navy
ACCENT = "#F5B700"   # amber: titles and decorative lines only
TEXT = "#F4F1EA"     # warm white

SAFE = 0.10          # 10% safe margin (Ken Burns crops up to ~6% per edge)
MIN_CONTRAST = 4.5
SS = 2               # supersampling factor for decorative shapes


# ------------------------------------------------------------------ helpers
def rgb(h, a=None):
    h = h.lstrip("#")
    c = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return c if a is None else c + (a,)


def lum(c):
    """WCAG 2.x relative luminance of an sRGB triple (0-255)."""
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def font(weight, px):
    if not features.check("raqm"):
        sys.exit("libraqm missing: Arabic would render disconnected and reversed")
    return ImageFont.truetype(str(FONTS / f"Tajawal-{weight}.ttf"), px,
                              layout_engine=ImageFont.Layout.RAQM)


AR = {"direction": "rtl", "language": "ar"}


# --------------------------------------------------------------- background
def base(W, H):
    """Navy field + very soft warm-white radial glow (brand colours only)."""
    img = Image.new("RGB", (W, H), rgb(BG))
    glow = Image.radial_gradient("L").resize((W, H), Image.BICUBIC)  # 0 centre -> 255 edge
    glow = ImageChops.invert(glow).point(lambda v: int(max(0, v - 90) * 0.16))  # max ~26/255
    img.paste(Image.new("RGB", (W, H), rgb(TEXT)), (0, 0), glow)
    return img


def deco_layer(W, H):
    return Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))


def flatten(img, layer):
    small = layer.resize(img.size, Image.LANCZOS)
    out = img.convert("RGBA")
    out.alpha_composite(small)
    return out.convert("RGB")


def rings(d, W, H, cx, cy, radii, alpha, width):
    """Faint concentric geometric circles (the recurring motif)."""
    for i, r in enumerate(radii):
        R = r * H * SS
        d.ellipse([cx * W * SS - R, cy * H * SS - R, cx * W * SS + R, cy * H * SS + R],
                  outline=rgb(TEXT, max(6, alpha - 6 * i)), width=max(1, int(width * H * SS)))


def accent_rule(d, W, H, cy, half_w, thick):
    y, t = cy * H * SS, thick * H * SS / 2
    d.rounded_rectangle([(0.5 - half_w) * W * SS, y - t, (0.5 + half_w) * W * SS, y + t],
                        radius=t, fill=rgb(ACCENT, 255))


# --------------------------------------------------------------------- text
def place_text(img, report, name, text, weight, size_rel, cy_rel, color, cx=0.5):
    """Draw centred Arabic text; record bbox, margins and measured contrast."""
    W, H = img.size
    f = font(weight, round(size_rel * H))
    pos = (cx * W, cy_rel * H)
    d = ImageDraw.Draw(img)
    bbox = d.textbbox(pos, text, font=f, anchor="mm", **AR)
    # contrast against the background actually under the text box (before drawing it)
    region = img.crop(tuple(int(v) for v in bbox)).convert("RGB")
    px = list(region.get_flattened_data() if hasattr(region, "get_flattened_data") else region.getdata())
    ratios = [contrast(rgb(color), p) for p in px]
    worst, mean = min(ratios), sum(ratios) / len(ratios)
    d.text(pos, text, font=f, fill=rgb(color), anchor="mm", **AR)
    x0, y0, x1, y1 = bbox
    lim = (SAFE * W, SAFE * H, (1 - SAFE) * W, (1 - SAFE) * H)
    margins = (x0 / W, y0 / H, 1 - x1 / W, 1 - y1 / H)   # left, top, right, bottom
    ok_safe = x0 >= lim[0] and y0 >= lim[1] and x1 <= lim[2] and y1 <= lim[3]
    report.append(dict(card=name, text=text, px=f.size, bbox=tuple(round(v) for v in bbox),
                       limits=tuple(round(v) for v in lim), margins=margins,
                       safe=ok_safe, worst=worst, mean=mean, ok_contrast=worst >= MIN_CONTRAST,
                       role="title" if weight == "ExtraBold" else "secondary"))


# ------------------------------------------------------- 4-step progress line
STEPS = ["فكرة", "نص", "صورة", "مونتاج"]


def node_xs(W, span):
    """RTL: step 1 is the rightmost node, step 4 the leftmost."""
    return [W * (0.5 + span / 2 - span * k / 3) for k in range(4)]


def glow(img, W, H, cy, span, r):
    """Soft amber glow under a lit line (final resolution, blurred mask)."""
    from PIL import ImageFilter
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    xs, y = node_xs(W, span), cy * H
    d.line([(xs[0], y), (xs[-1], y)], fill=255, width=max(1, int(0.016 * H)))
    for x in xs:
        R = 2.0 * r * H
        d.ellipse([x - R, y - R, x + R, y + R], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(0.03 * H)).point(lambda v: int(v * 0.42))
    img.paste(Image.new("RGB", (W, H), rgb(ACCENT)), (0, 0), m)


def nodes4(d, W, H, cy, span, r, states):
    """states per step: off | pending | done | active | lit."""
    xs = [x * SS for x in node_xs(W, span)]
    y, lw = cy * H * SS, max(1, int(0.004 * H * SS))
    on = {"done", "active", "lit"}
    for k in range(3):
        col = rgb(ACCENT, 255) if states[k + 1] in on else rgb(TEXT, 45)
        d.line([(xs[k], y), (xs[k + 1], y)], fill=col, width=lw)
    for x, s in zip(xs, states):
        R = r * H * SS
        if s == "off":
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(BG, 255), outline=rgb(TEXT, 70), width=lw * 2)
        elif s == "pending":
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(BG, 255), outline=rgb(TEXT, 110), width=lw * 2)
        elif s == "done":
            R *= 0.7
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))
        elif s == "active":
            Rh = R * 1.9
            d.ellipse([x - Rh, y - Rh, x + Rh, y + Rh], outline=rgb(ACCENT, 110), width=lw)
            R *= 1.35
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))
        else:  # lit
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))
    return [x / SS for x in xs]


# ---------------------------------------------------------------- step icons
def pen(W, H, cx, cy):
    """Map (u, v) in units of H around (cx W, cy H) to supersampled pixels."""
    return lambda u, v: ((cx * W + u * H) * SS, (cy * H + v * H) * SS)


def icon_bulb(d, W, H, cx, cy):
    import math
    P, k = pen(W, H, cx, cy), H * SS
    lw = int(0.008 * k)
    c, R = P(0, -0.03), 0.085 * k
    d.ellipse([c[0] - R, c[1] - R, c[0] + R, c[1] + R], fill=rgb(ACCENT, 45), outline=rgb(ACCENT, 255), width=lw)
    d.polygon([P(-0.042, 0.042), P(0.042, 0.042), P(0.034, 0.088), P(-0.034, 0.088)], fill=rgb(BG, 255))
    d.line([P(-0.042, 0.042), P(-0.034, 0.088)], fill=rgb(ACCENT, 255), width=lw)
    d.line([P(0.042, 0.042), P(0.034, 0.088)], fill=rgb(ACCENT, 255), width=lw)
    for v, hw in ((0.100, 0.036), (0.122, 0.028)):
        a, b = P(-hw, v - 0.007), P(hw, v + 0.007)
        d.rounded_rectangle([a, b], radius=0.007 * k, fill=rgb(TEXT, 220))
    d.line([P(-0.03, 0.0), P(-0.015, -0.035), P(0, 0.0), P(0.015, -0.035), P(0.03, 0.0)],
           fill=rgb(ACCENT, 255), width=int(0.006 * k), joint="curve")
    for a in range(0, 181, 30):
        t = math.radians(a)
        d.line([P(0.112 * math.cos(t), -0.03 - 0.112 * math.sin(t)),
                P(0.145 * math.cos(t), -0.03 - 0.145 * math.sin(t))], fill=rgb(ACCENT, 230), width=lw)


def icon_script(d, W, H, cx, cy):
    P, k = pen(W, H, cx, cy), H * SS
    lw = int(0.006 * k)
    d.rounded_rectangle([P(-0.10, -0.125), P(0.10, 0.125)], radius=0.012 * k,
                        fill=rgb(TEXT, 28), outline=rgb(TEXT, 230), width=lw)
    d.line([P(0.07, -0.088), P(-0.02, -0.088)], fill=rgb(ACCENT, 255), width=int(0.012 * k))  # heading, RTL right-aligned
    for v, x_end in ((-0.055, -0.07), (-0.030, -0.04), (-0.005, -0.06)):
        d.line([P(0.07, v), P(x_end, v)], fill=rgb(TEXT, 170), width=lw)
    x0, x1, y0, y1 = -0.07, 0.07, 0.020, 0.100
    d.rectangle([P(x0, y0), P(x1, y0 + 0.022)], fill=rgb(ACCENT, 210))
    d.rectangle([P(x0, y0), P(x1, y1)], outline=rgb(TEXT, 170), width=int(0.004 * k))
    for v in (y0 + 0.022, y0 + 0.050):
        d.line([P(x0, v), P(x1, v)], fill=rgb(TEXT, 150), width=int(0.003 * k))
    for u in (-0.023, 0.023):
        d.line([P(u, y0), P(u, y1)], fill=rgb(TEXT, 150), width=int(0.003 * k))


def icon_frame(d, W, H, cx, cy):
    P, k = pen(W, H, cx, cy), H * SS
    lw = int(0.008 * k)
    d.rectangle([P(-0.17, -0.11), P(0.06, 0.11)], fill=rgb(TEXT, 20), outline=rgb(TEXT, 230), width=lw)
    s, R = P(0.0, -0.045), 0.024 * k
    d.ellipse([s[0] - R, s[1] - R, s[0] + R, s[1] + R], fill=rgb(ACCENT, 255))
    d.polygon([P(-0.155, 0.095), P(-0.085, -0.010), P(-0.035, 0.050), P(-0.005, 0.020), P(0.045, 0.095)],
              fill=rgb(TEXT, 150))
    for v, fill in ((-0.075, BG), (0.0, ACCENT), (0.075, TEXT)):   # the three brand colours
        c, R = P(0.125, v), 0.030 * k
        d.ellipse([c[0] - R, c[1] - R, c[0] + R, c[1] + R], fill=rgb(fill, 255),
                  outline=rgb(TEXT, 200), width=int(0.004 * k))


def icon_timeline(d, W, H, cx, cy):
    import math
    P, k = pen(W, H, cx, cy), H * SS
    d.rounded_rectangle([P(-0.30, -0.095), P(0.30, -0.010)], radius=0.012 * k,
                        fill=rgb(TEXT, 18), outline=rgb(TEXT, 90), width=int(0.003 * k))
    clips = [(0.285, 0.155, ACCENT, 230), (0.145, 0.010, TEXT, 200), (0.0, -0.13, ACCENT, 230), (-0.14, -0.285, TEXT, 200)]
    for a, b, c, al in clips:
        d.rounded_rectangle([P(b, -0.083), P(a, -0.022)], radius=0.008 * k, fill=rgb(c, al))
    n = 41
    for i in range(n):
        u = -0.30 + 0.60 * i / (n - 1)
        h = 0.012 + 0.040 * abs(math.sin(i * 0.7) * math.cos(i * 0.23))
        d.line([P(u, 0.065 - h), P(u, 0.065 + h)], fill=rgb(ACCENT, 210), width=int(0.006 * k))
    d.line([P(-0.06, -0.125), P(-0.06, 0.120)], fill=rgb(TEXT, 240), width=int(0.004 * k))
    d.polygon([P(-0.078, -0.135), P(-0.042, -0.135), P(-0.06, -0.110)], fill=rgb(TEXT, 240))


ICONS = {1: icon_bulb, 2: icon_script, 3: icon_frame, 4: icon_timeline}


# -------------------------------------------------------------------- cards
QUESTION = "كيف يولد فيديو من لا شيء؟"
HOOK_Y, HOOK_SPAN, HOOK_R = 0.56, 0.56, 0.030


def card_hook(W, H, report, lit):
    img = base(W, H)
    if lit:
        glow(img, W, H, HOOK_Y, HOOK_SPAN, HOOK_R)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.92, 0.10, [0.26, 0.36, 0.46], 22, 0.0022)
    rings(d, W, H, 0.07, 0.92, [0.20, 0.30], 18, 0.0022)
    xs = nodes4(d, W, H, HOOK_Y, HOOK_SPAN, HOOK_R, ["lit"] * 4 if lit else ["off"] * 4)
    img = flatten(img, layer)
    name = "s01b" if lit else "s01a"
    place_text(img, report, name, QUESTION, "ExtraBold", 0.105, 0.300, TEXT)
    if lit:
        for x, s in zip(xs, STEPS):
            place_text(img, report, name, s, "Bold", 0.052, 0.665, TEXT, cx=x / W)
    return img


def card_step(W, H, report, active):
    """Steps s02-s05: background only (vt.py draws the title + captions)."""
    if not 1 <= active <= 4:
        sys.exit("--active must be 1..4")
    img = base(W, H)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    corner = [(0.92, 0.10), (0.08, 0.10), (0.92, 0.12), (0.08, 0.12)][active - 1]
    rings(d, W, H, *corner, [0.24, 0.34, 0.44], 22, 0.0022)
    states = ["done"] * (active - 1) + ["active"] + ["pending"] * (4 - active)
    nodes4(d, W, H, 0.175, 0.46, 0.026, states)
    ICONS[active](d, W, H, 0.5, 0.415)       # icon spans ~0.25-0.56 H, clear of the panel
    return flatten(img, layer)


def card_outro(W, H, report):
    img = base(W, H)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.08, 0.10, [0.28, 0.38, 0.48], 24, 0.0022)
    rings(d, W, H, 0.92, 0.90, [0.20, 0.30], 18, 0.0022)
    span, cy = 0.40, 0.70
    xs = nodes4(d, W, H, cy, span, 0.022, ["lit"] * 4)
    # play button at the end of the line (RTL end = left)
    px, R, y = (xs[-1] - 0.085 * W) * SS, 0.048 * H * SS, cy * H * SS
    d.line([(xs[-1] * SS, y), (px, y)], fill=rgb(ACCENT, 255), width=max(1, int(0.004 * H * SS)))
    d.ellipse([px - R, y - R, px + R, y + R], fill=rgb(ACCENT, 255))
    t = R * 0.45
    d.polygon([(px - t * 0.7, y - t), (px - t * 0.7, y + t), (px + t * 1.05, y)], fill=rgb(BG, 255))
    img = flatten(img, layer)
    place_text(img, report, "s06", "أربع خطوات...", "ExtraBold", 0.110, 0.330, ACCENT)
    place_text(img, report, "s06", "وفيديو من لا شيء", "ExtraBold", 0.110, 0.490, TEXT)
    return img


CARDS = {
    "s01a": lambda W, H, r: card_hook(W, H, r, lit=False),
    "s01b": lambda W, H, r: card_hook(W, H, r, lit=True),
    "s02": lambda W, H, r: card_step(W, H, r, 1),
    "s03": lambda W, H, r: card_step(W, H, r, 2),
    "s04": lambda W, H, r: card_step(W, H, r, 3),
    "s05": lambda W, H, r: card_step(W, H, r, 4),
    "s06": card_outro,
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", default="1920x1080", help="WxH, e.g. 3840x2160")
    ap.add_argument("--out", default=str(HERE), help="output folder (default: this folder)")
    ap.add_argument("--active", type=int, help="render only the step-N card (1..4 -> s02..s05)")
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.lower().split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cards = CARDS
    if a.active is not None:
        if not 1 <= a.active <= 4:
            sys.exit("--active must be 1..4")
        name = f"s0{a.active + 1}"
        cards = {name: CARDS[name]}
    report, fail = [], False
    for name, fn in cards.items():
        img = fn(W, H, report)
        assert img.size == (W, H) and img.mode == "RGB"
        img.save(out / f"{name}.png", optimize=True)
        print(f"wrote {out / (name + '.png')}  {W}x{H} RGB")
    print(f"\nbrand contrast: accent/bg {contrast(rgb(ACCENT), rgb(BG)):.2f}:1, "
          f"text/bg {contrast(rgb(TEXT), rgb(BG)):.2f}:1\n")
    s = H / 1080
    for r in report:
        min_px = (96 if r["role"] == "title" else 48) * s
        ok_px = r["px"] >= min_px
        ok = r["safe"] and r["ok_contrast"] and ok_px
        fail |= not ok
        l, t, rt, b = (f"{m * 100:.1f}%" for m in r["margins"])
        print(f"[{'OK ' if ok else 'FAIL'}] {r['card']} \"{r['text']}\" {r['px']}px (min {min_px:.0f}) "
              f"margins L {l} T {t} R {rt} B {b}; contrast worst {r['worst']:.2f}:1")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
