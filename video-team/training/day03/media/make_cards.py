#!/usr/bin/env python3
"""make_cards.py - day 03: static scene cards driven by timeline.json.

Evolved from day02/media/make_cards.py. Content is NOT hard-coded: the script
reads ../timeline.json and renders every scene whose background is a .png,
using its `template`:
    rule          big amber number + sentence (keyword in accent) + optional sub line
                  + 5 RTL progress nodes (node 1 = rightmost, `active` lit)
    quote         takeaway sentence (keyword in accent) + accent rule + sub line
    before_after  right "before" mock (black full-width box) vs left "after"
                  (brand panel fitted to text) + sentence
plus any motion `base` .png (plain brand background for motion.py).
A scene with a vt.py `title` gets the decoration only (no text drawn twice).

    python3 make_cards.py                       # 1920x1080 into this folder
    python3 make_cards.py --size 3840x2160      # 4K, same layout (all sizes relative)
    python3 make_cards.py --size 960x540 --out /tmp/preview --only s02,s03

Checks per text (exit 1 on any failure): 10% safe margin on the ink bbox,
WCAG contrast >= 4.5 against the real pixels under the bbox (every segment of
a two-colour line, measured before anything is drawn), minimum font size.
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, features

HERE = Path(__file__).resolve().parent
FONTS = HERE.parents[2] / "assets" / "fonts"     # video-team/assets/fonts

BG, ACCENT, TEXT = "#0F1B2D", "#F5B700", "#F4F1EA"   # brand, days 1-3
SAFE, MIN_CONTRAST, SS = 0.10, 4.5, 2
AR = {"direction": "rtl", "language": "ar"}


# ------------------------------------------------------------------ helpers
def rgb(h, a=None):
    h = h.lstrip("#")
    c = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return c if a is None else c + (a,)


def lum(c):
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
    return ImageFont.truetype(str(FONTS / f"Tajawal-{weight}.ttf"), px, layout_engine=ImageFont.Layout.RAQM)


def worst_contrast(img, bbox, color):
    """Worst WCAG ratio of `color` over the unique pixels under bbox."""
    x0, y0, x1, y1 = (int(round(v)) for v in bbox)
    reg = img.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1))).convert("RGB")
    return min(contrast(rgb(color), c) for _, c in reg.getcolors(reg.width * reg.height))


def record(report, name, text, px, role, bbox, worst, W, H):
    x0, y0, x1, y1 = bbox
    m = (x0 / W, y0 / H, 1 - x1 / W, 1 - y1 / H)    # left, top, right, bottom
    report.append(dict(card=name, text=text, px=px, role=role, margins=m,
                       safe=min(m) >= SAFE, worst=worst, ok_contrast=worst >= MIN_CONTRAST))


# --------------------------------------------------------------- background
def base(W, H):
    img = Image.new("RGB", (W, H), rgb(BG))
    glow = Image.radial_gradient("L").resize((W, H), Image.BICUBIC)
    glow = ImageChops.invert(glow).point(lambda v: int(max(0, v - 90) * 0.16))   # max ~26/255
    img.paste(Image.new("RGB", (W, H), rgb(TEXT)), (0, 0), glow)
    return img


def deco_layer(W, H):
    return Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))


def flatten(img, layer):
    out = img.convert("RGBA")
    out.alpha_composite(layer.resize(img.size, Image.LANCZOS))
    return out.convert("RGB")


def rings(d, W, H, cx, cy, radii, alpha, width):
    for i, r in enumerate(radii):
        R = r * H * SS
        d.ellipse([cx * W * SS - R, cy * H * SS - R, cx * W * SS + R, cy * H * SS + R],
                  outline=rgb(TEXT, max(6, alpha - 6 * i)), width=max(1, int(width * H * SS)))


def accent_rule(d, W, H, cy, half_w, thick):
    y, t = cy * H * SS, thick * H * SS / 2
    d.rounded_rectangle([(0.5 - half_w) * W * SS, y - t, (0.5 + half_w) * W * SS, y + t],
                        radius=t, fill=rgb(ACCENT, 255))


def nodes(d, W, H, cy, span, r, states):
    """RTL progress line: states[0] is the rightmost node. off|pending|done|active|lit."""
    n = len(states)
    xs = [W * (0.5 + span / 2 - span * k / (n - 1)) * SS for k in range(n)]
    y, lw = cy * H * SS, max(1, int(0.004 * H * SS))
    on = {"done", "active", "lit"}
    for k in range(n - 1):
        d.line([(xs[k], y), (xs[k + 1], y)], fill=rgb(ACCENT, 255) if states[k + 1] in on else rgb(TEXT, 45), width=lw)
    for x, s in zip(xs, states):
        R = r * H * SS
        if s in ("off", "pending"):
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(BG, 255),
                      outline=rgb(TEXT, 70 if s == "off" else 110), width=lw * 2)
        elif s == "done":
            R *= 0.7
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))
        elif s == "active":
            Rh = R * 1.9
            d.ellipse([x - Rh, y - Rh, x + Rh, y + Rh], outline=rgb(ACCENT, 110), width=lw)
            R *= 1.35
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))
        else:
            d.ellipse([x - R, y - R, x + R, y + R], fill=rgb(ACCENT, 255))


# --------------------------------------------------------------------- text
def place_text(img, report, name, text, weight, size_rel, cy, color, cx=0.5):
    W, H = img.size
    f = font(weight, round(size_rel * H))
    d = ImageDraw.Draw(img)
    pos = (cx * W, cy * H)
    bbox = d.textbbox(pos, text, font=f, anchor="mm", **AR)
    worst = worst_contrast(img, bbox, color)
    d.text(pos, text, font=f, fill=rgb(color), anchor="mm", **AR)
    record(report, name, text, f.size, "title" if weight == "ExtraBold" else "secondary", bbox, worst, W, H)


def split_keyword(text, kw, color, kcolor):
    """Logical-order segments; (None, None) = one space gap. Split only at spaces/joins
    that do not change Arabic shaping."""
    i = text.find(kw) if kw else -1
    if i < 0:
        return [(text, color)]
    pre, suf, items = text[:i], text[i + len(kw):], []
    if pre.strip():
        items.append((pre.strip(), color))
        if pre.endswith(" "):
            items.append((None, None))
    items.append((kw, kcolor))
    if suf.strip():
        if suf.startswith(" "):
            items.append((None, None))
        items.append((suf.strip(), color))
    return items


def place_rich(img, report, name, text, kw, weight, size_rel, cy, color=TEXT, kcolor=ACCENT, max_w=0.78):
    """One centred RTL line with the keyword in the accent colour. Segments share one
    baseline (anchor 'rs') and are laid right->left in logical order; auto-shrinks to
    max_w (never below the size floor)."""
    W, H = img.size
    d = ImageDraw.Draw(img)
    items = split_keyword(text, kw, color, kcolor)
    px = round(size_rel * H)
    floor = round((96 if weight == "ExtraBold" else 48) * H / 1080)
    while True:
        f = font(weight, px)
        gap = d.textlength(" ", font=f)
        widths = [gap if s is None else d.textlength(s, font=f, **AR) for s, _ in items]
        total = sum(widths)
        if total <= max_w * W or px <= floor:
            break
        px -= 2
    fb = d.textbbox((0, 0), text, font=f, anchor="ls", **AR)
    by = cy * H - (fb[1] + fb[3]) / 2
    x, plan = W / 2 + total / 2, []
    for (s, c), w in zip(items, widths):
        if s is not None:
            plan.append((s, c, (x, by), d.textbbox((x, by), s, font=f, anchor="rs", **AR)))
        x -= w
    worst = min(worst_contrast(img, bb, c) for _, c, _, bb in plan)   # all checks before any drawing
    for s, c, pos, _ in plan:
        d.text(pos, s, font=f, fill=rgb(c), anchor="rs", **AR)
    u = (min(b[0] for *_, b in plan), min(b[1] for *_, b in plan),
         max(b[2] for *_, b in plan), max(b[3] for *_, b in plan))
    record(report, name, text, f.size, "title" if weight == "ExtraBold" else "secondary", u, worst, W, H)


# ---------------------------------------------------------------- templates
def card_base(W, H, report, sc, name):
    """Plain brand background for motion.py (no text, no nodes)."""
    img, layer = base(W, H), deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.92, 0.10, [0.26, 0.36, 0.46], 22, 0.0022)
    rings(d, W, H, 0.07, 0.92, [0.20, 0.30], 18, 0.0022)
    return flatten(img, layer)


def card_rule(W, H, report, sc, name):
    n = int(sc.get("rule_no", 1))
    total = int(sc.get("nodes", 5))
    act = int(sc.get("active", n))
    if not 1 <= act <= total:
        sys.exit(f"{name}: active must be 1..{total}")
    img, layer = base(W, H), deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, *[(0.92, 0.10), (0.08, 0.10)][(n - 1) % 2], [0.24, 0.34, 0.44], 22, 0.0022)
    cx, cy, R = 0.5 * W * SS, 0.285 * H * SS, 0.165 * H * SS     # ring around the number
    d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=rgb(ACCENT, 150), width=max(1, int(0.004 * H * SS)))
    nodes(d, W, H, 0.82, 0.34, 0.017, ["done"] * (act - 1) + ["active"] + ["pending"] * (total - act))
    img = flatten(img, layer)
    if sc.get("title"):
        return img
    place_text(img, report, name, str(n), "ExtraBold", 0.27, 0.285, ACCENT)
    place_rich(img, report, name, sc["card_text"], sc.get("keyword"), "ExtraBold", 0.092, 0.555)
    if sc.get("sub_text"):
        place_text(img, report, name, sc["sub_text"], "Bold", 0.05, 0.675, TEXT)
    return img


def card_quote(W, H, report, sc, name):
    img, layer = base(W, H), deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.08, 0.12, [0.22, 0.32, 0.42], 22, 0.0022)
    rings(d, W, H, 0.92, 0.88, [0.18, 0.28], 18, 0.0022)
    accent_rule(d, W, H, 0.555, 0.06, 0.008)
    img = flatten(img, layer)
    if sc.get("title"):
        return img
    place_rich(img, report, name, sc["card_text"], sc.get("keyword"), "ExtraBold", 0.105, 0.43)
    if sc.get("sub_text"):
        place_text(img, report, name, sc["sub_text"], "Bold", 0.055, 0.665, TEXT)
    return img


def card_before_after(W, H, report, sc, name):
    img, layer = base(W, H), deco_layer(W, H)
    d = ImageDraw.Draw(layer)
    rings(d, W, H, 0.08, 0.92, [0.18, 0.28], 18, 0.0022)
    k, fy0, fy1 = H * SS, 0.27, 0.62
    for side, (x0, x1) in (("before", (0.53, 0.88)), ("after", (0.12, 0.47))):
        P = lambda u, v, x0=x0, x1=x1: ((x0 + u * (x1 - x0)) * W * SS, (fy0 + v * (fy1 - fy0)) * H * SS)
        d.rounded_rectangle([P(0, 0), P(1, 1)], radius=0.012 * k, fill=rgb(TEXT, 40),
                            outline=rgb(TEXT, 140), width=max(1, int(0.003 * k)))
        d.polygon([P(0.01, 0.985), P(0.01, 0.80), P(0.25, 0.42), P(0.42, 0.66), P(0.62, 0.30),
                   P(0.99, 0.80), P(0.99, 0.985)], fill=rgb(TEXT, 60))          # "scene" mountains
        c, R = P(0.80, 0.22), 0.035 * k
        d.ellipse([c[0] - R, c[1] - R, c[0] + R, c[1] + R], fill=rgb(ACCENT, 200))
        t = max(1, int(0.013 * k))
        if side == "before":    # black box across the whole frame
            d.rectangle([P(0.0, 0.66), P(1.0, 0.94)], fill=(0, 0, 0, 255))
            d.line([P(0.20, 0.74), P(0.80, 0.74)], fill=rgb(TEXT, 255), width=t)
            d.line([P(0.30, 0.86), P(0.70, 0.86)], fill=rgb(TEXT, 255), width=t)
        else:                   # brand panel fitted to the text
            d.rounded_rectangle([P(0.27, 0.64), P(0.73, 0.95)], radius=0.010 * k, fill=rgb(BG, 255))
            d.line([P(0.33, 0.74), P(0.67, 0.74)], fill=rgb(TEXT, 255), width=t)
            d.line([P(0.38, 0.86), P(0.49, 0.86)], fill=rgb(ACCENT, 255), width=t)
            d.line([P(0.52, 0.86), P(0.62, 0.86)], fill=rgb(TEXT, 255), width=t)
    y = 0.445 * H * SS                                              # RTL arrow: before -> after
    d.polygon([(0.488 * W * SS, y), (0.512 * W * SS, y - 0.03 * k), (0.512 * W * SS, y + 0.03 * k)],
              fill=rgb(ACCENT, 255))
    img = flatten(img, layer)
    if sc.get("title"):
        return img
    labels = sc.get("labels", {"right": "قبل", "left": "بعد"})
    place_text(img, report, name, labels["right"], "Bold", 0.06, 0.19, TEXT, cx=0.705)
    place_text(img, report, name, labels["left"], "Bold", 0.06, 0.19, ACCENT, cx=0.295)
    place_rich(img, report, name, sc["card_text"], sc.get("keyword"), "ExtraBold", 0.092, 0.765)
    return img


TEMPLATES = {"rule": card_rule, "quote": card_quote, "before_after": card_before_after}


def jobs_from(tl):
    jobs = {}
    for sc in tl["scenes"]:
        bg, t = sc.get("background", ""), sc.get("template")
        if bg.endswith(".png"):
            if t not in TEMPLATES:
                sys.exit(f"{sc['id']}: static background {bg} needs template in {list(TEMPLATES)}")
            jobs[Path(bg).stem] = (TEMPLATES[t], sc)
        mb = (sc.get("motion") or {}).get("base", "")
        if mb.endswith(".png"):
            jobs.setdefault(Path(mb).stem, (card_base, sc))
    return jobs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--out", default=str(HERE))
    ap.add_argument("--timeline", default=str(HERE.parent / "timeline.json"))
    ap.add_argument("--only", help="comma list of card names, e.g. s02,s07")
    a = ap.parse_args()
    W, H = (int(v) for v in a.size.lower().split("x"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = jobs_from(json.loads(Path(a.timeline).read_text(encoding="utf-8")))
    if a.only:
        jobs = {n: j for n, j in jobs.items() if n in a.only.split(",")}
    report = []
    for name, (fn, sc) in jobs.items():
        img = fn(W, H, report, sc, name)
        assert img.size == (W, H) and img.mode == "RGB"
        img.save(out / f"{name}.png", optimize=True)
        print(f"wrote {out / (name + '.png')}  {W}x{H} RGB")
    fail, s = False, H / 1080
    for r in report:
        min_px = (96 if r["role"] == "title" else 48) * s
        ok = r["safe"] and r["ok_contrast"] and r["px"] >= min_px - 0.5
        fail |= not ok
        l, t, rt, b = (f"{m * 100:.1f}%" for m in r["margins"])
        print(f"[{'OK ' if ok else 'FAIL'}] {r['card']} \"{r['text']}\" {r['px']}px (min {min_px:.0f}) "
              f"L {l} T {t} R {rt} B {b}; contrast worst {r['worst']:.2f}:1")
    if report:
        print(f"SUMMARY cards={len(jobs)} texts={len(report)} min_contrast={min(r['worst'] for r in report):.2f} "
              f"min_margin={min(min(r['margins']) for r in report) * 100:.1f}")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
