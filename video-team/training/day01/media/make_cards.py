#!/usr/bin/env python3
"""make_cards.py - day 01 cards (s01 title, s02 roles background, s05 outro).

Local and free: Pillow + Tajawal (+ libraqm for Arabic shaping/RTL).
Every size and position is relative to the frame height/width, so the same
script re-renders the cards at any rung of the quality ladder at no cost:

    python3 make_cards.py                      # 1920x1080 (default)
    python3 make_cards.py --size 3840x2160     # 4K
    python3 make_cards.py --size 960x540 --out /tmp/preview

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

# brand (brief day01 section 3) - the only three colours allowed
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


def five_nodes(d, W, H, cy, span, r, filled=2, line=True):
    """Five agents = five nodes on a thin amber line, one highlighted."""
    xs = [W * (0.5 - span / 2 + span * k / 4) for k in range(5)]
    y, R, lw = cy * H * SS, r * H * SS, max(1, int(0.003 * H * SS))
    if line:
        d.line([(xs[0] * SS, y), (xs[-1] * SS, y)], fill=rgb(ACCENT, 140), width=lw)
    for k, x in enumerate(xs):
        x *= SS
        box = [x - R, y - R, x + R, y + R]
        if k == filled:
            d.ellipse(box, fill=rgb(ACCENT, 255))
        else:
            d.ellipse(box, fill=rgb(BG, 255), outline=rgb(ACCENT, 200), width=lw * 2)


def accent_rule(d, W, H, cy, half_w, thick):
    y, t = cy * H * SS, thick * H * SS / 2
    d.rounded_rectangle([(0.5 - half_w) * W * SS, y - t, (0.5 + half_w) * W * SS, y + t],
                        radius=t, fill=rgb(ACCENT, 255))


# --------------------------------------------------------------------- text
def place_text(img, report, name, text, weight, size_rel, cy_rel, color):
    """Draw centred Arabic text; record bbox, margins and measured contrast."""
    W, H = img.size
    f = font(weight, round(size_rel * H))
    pos = (W / 2, cy_rel * H)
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


# -------------------------------------------------------------------- cards
def card_s01(W, H, report):
    img = base(W, H)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.90, 0.12, [0.30, 0.40, 0.50], 26, 0.0022)
    rings(d, W, H, 0.10, 0.92, [0.22, 0.32], 22, 0.0022)
    five_nodes(d, W, H, cy=0.255, span=0.20, r=0.011, filled=2)
    accent_rule(d, W, H, cy=0.535, half_w=0.07, thick=0.007)
    img = flatten(img, layer)
    place_text(img, report, "s01", "فريق الفيديو", "ExtraBold", 0.140, 0.420, ACCENT)
    place_text(img, report, "s01", "خمسة عملاء، فيديو واحد", "Bold", 0.060, 0.640, TEXT)
    return img


def card_s02(W, H, report):
    """Roles background, no text. Centre and lower third kept quiet for vt.py's
    lower-third title panel (~y 0.60-0.76 H) and the burned captions (> 0.87 H)."""
    img = base(W, H)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.92, 0.10, [0.26, 0.36, 0.46], 24, 0.0022)
    rings(d, W, H, 0.06, 0.12, [0.18, 0.27], 18, 0.0022)
    five_nodes(d, W, H, cy=0.24, span=0.46, r=0.028, filled=2)
    img = flatten(img, layer)
    return img


def card_s05(W, H, report):
    img = base(W, H)
    layer = deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.10, 0.10, [0.30, 0.40, 0.50], 26, 0.0022)
    rings(d, W, H, 0.90, 0.90, [0.22, 0.32], 22, 0.0022)
    accent_rule(d, W, H, cy=0.545, half_w=0.07, thick=0.007)
    five_nodes(d, W, H, cy=0.745, span=0.14, r=0.008, filled=0, line=False)  # RTL: the last step is the leftmost
    img = flatten(img, layer)
    place_text(img, report, "s05", "من الفكرة إلى الشاشة", "ExtraBold", 0.110, 0.440, ACCENT)
    place_text(img, report, "s05", "فريق الفيديو", "Bold", 0.055, 0.645, TEXT)
    return img


CARDS = {"s01": card_s01, "s02": card_s02, "s05": card_s05}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", default="1920x1080", help="WxH, e.g. 3840x2160")
    ap.add_argument("--out", default=str(HERE), help="output folder (default: this folder)")
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.lower().split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report, fail = [], False
    for name, fn in CARDS.items():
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
        print(f"[{'OK ' if ok else 'FAIL'}] {r['card']} \"{r['text']}\" {r['px']}px (min {min_px:.0f})\n"
              f"       bbox {r['bbox']} vs safe box {r['limits']}\n"
              f"       margins L {l} T {t} R {rt} B {b} (need >= {SAFE * 100:.0f}%)\n"
              f"       contrast worst {r['worst']:.2f}:1, mean {r['mean']:.2f}:1 (need >= {MIN_CONTRAST})")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
