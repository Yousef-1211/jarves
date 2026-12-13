#!/usr/bin/env python3
"""motion.py - reusable motion-graphics clips, local and free (Pillow + ffmpeg).

Pillow draws every frame in the brand identity (navy / amber / warm white,
Tajawal + libraqm for Arabic RTL) and the raw RGB frames are piped straight to
ffmpeg's stdin: no intermediate PNG files. Output: libx264, yuv420p, crf 18,
exactly round(duration * fps) frames. Every size/position is relative to the
frame, so --size 3840x2160 renders 4K natively at no extra cost.

Presets (entrances use cubic ease-out, pulses use sin(pi*p)):
  counter_slide    big counter N->M (pop-in each step) then title slides in from the right
  pulse_progress   n nodes on a line; the active node walks right->left with pulse + halo
  fill_bar         timeline bar filled by a waveform right->left, counter 0->X, end-marker flash
  pulse_all_slide  all nodes pulse together, title slides in, sub line fades in
  title            title slides in from the right + sub fades up
  words            words fade up one by one (RTL order), keyword words in accent
Timeline aliases: counter+slide_in, pulse_all+slide_in, slide_in, fade_up, pulse, counter.

From a timeline (uses card_text / keyword / sub_text / duration / background /
motion.type / motion.base; numeric keys inside "motion" override preset params):
  python3 motion.py --timeline training/day03/timeline.json --scene m01 --scene m05
  python3 motion.py --timeline training/day03/timeline.json --scene all --size 3840x2160
Stand-alone:
  python3 motion.py --type title --text "..." --keyword "..." --sub "..." --duration 4 --out x.mp4
  python3 motion.py --type fill_bar --text "..." --set fill=3 --set count_to=30 --duration 4 --out y.mp4
  --bg image.png (cover-fit background), --colors "#0F1B2D,#F5B700,#F4F1EA" (bg,accent,text)
"""
import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageChops, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parents[1]          # video-team/
FONTS = ROOT / "assets" / "fonts"
BRAND = {"bg": "#0F1B2D", "accent": "#F5B700", "text": "#F4F1EA"}
SAFE = 0.10        # 10% safe margin for text
SS = 2             # supersampling for shapes
AR = {"direction": "rtl", "language": "ar"}


# ------------------------------------------------------------------ helpers
def rgb(h, a=None):
    h = h.lstrip("#")
    c = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return c if a is None else c + (max(0, min(255, int(a))),)


def mix(a, b, k):
    """k of colour a + (1-k) of colour b, opaque RGBA."""
    return tuple(round(x * k + y * (1 - k)) for x, y in zip(rgb(a), rgb(b))) + (255,)


def clamp(x):
    return 0.0 if x <= 0 else 1.0 if x >= 1 else x


def prog(t, start, dur):
    """Linear 0..1 progress of an animation that starts at `start` and lasts `dur`."""
    return clamp((t - start) / dur) if dur > 0 else float(t >= start)


def ease_out(p):            # cubic ease-out: fast start, soft landing
    return 1 - (1 - clamp(p)) ** 3


def ease_out_quad(p):       # gentler, for progress bars / counters
    return 1 - (1 - clamp(p)) ** 2


def bump(p):                # 0 -> 1 -> 0, for pulses
    p = clamp(p)
    return math.sin(math.pi * p) if 0 < p < 1 else 0.0


_FC = {}


def font(weight, px):
    key = (weight, int(px))
    if key not in _FC:
        if not features.check("raqm"):
            sys.exit("libraqm missing: Arabic would render disconnected and reversed")
        for w in (weight, "Bold", "Regular"):
            f = FONTS / f"Tajawal-{w}.ttf"
            if f.exists():
                _FC[key] = ImageFont.truetype(str(f), max(8, int(px)), layout_engine=ImageFont.Layout.RAQM)
                break
        else:
            sys.exit(f"Tajawal not found in {FONTS}")
    return _FC[key]


def segments(text, keyword, color, accent):
    if keyword and keyword in text:
        i = text.index(keyword)
        segs = [(text[:i], color), (keyword, accent), (text[i + len(keyword):], color)]
    else:
        segs = [(text, color)]
    return [s for s in segs if s[0]]


def text_layer(text, px, color, accent=None, keyword=None, weight="Bold", max_w=None, tight=True):
    """RGBA image of one RTL line; `keyword` drawn in `accent`; shrinks to fit max_w.
    Keyword boundaries should fall on spaces (segments are shaped separately)."""
    segs = segments(text, keyword, color, accent or color)
    while True:
        f = font(weight, px)
        ws = [f.getlength(s, **AR) for s, _ in segs]
        if max_w is None or sum(ws) <= max_w or px < 10:
            break
        px = int(px * max_w / sum(ws) * 0.98)
    asc, desc = f.getmetrics()
    pad = int(px * 0.2)
    img = Image.new("RGBA", (int(math.ceil(sum(ws))) + 2 * pad, asc + desc + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = img.width - pad
    for (s, c), w in zip(segs, ws):          # RTL: first segment is the right-most
        x -= w
        d.text((x, pad), s, font=f, fill=rgb(c, 255), **AR)
    bb = img.getbbox()
    return img.crop(bb) if (tight and bb) else img


def put(fr, layer, cx, cy, alpha=1.0, dx=0.0, dy=0.0, scale=1.0):
    """Composite an RGBA layer centred at (cx+dx, cy+dy) with opacity and scale."""
    if layer is None or alpha <= 0.004:
        return
    L = layer
    if abs(scale - 1) > 1e-3:
        L = L.resize((max(1, round(L.width * scale)), max(1, round(L.height * scale))), Image.BICUBIC)
    a = L.getchannel("A")
    if alpha < 0.996:
        a = a.point(lambda v: int(v * alpha + 0.5))
    fr.paste(L.convert("RGB"), (round(cx - L.width / 2 + dx), round(cy - L.height / 2 + dy)), a)


def shapes(fr, box, fn):
    """Anti-aliased shapes inside box (frame px): fn(draw, P) where P(x, y) maps frame px to canvas."""
    W, H = fr.size
    l, t = max(0, int(box[0])), max(0, int(box[1]))
    r, b = min(W, int(math.ceil(box[2]))), min(H, int(math.ceil(box[3])))
    L = Image.new("RGBA", ((r - l) * SS, (b - t) * SS), (0, 0, 0, 0))
    fn(ImageDraw.Draw(L), lambda x, y: ((x - l) * SS, (y - t) * SS))
    L = L.resize((r - l, b - t), Image.LANCZOS)
    fr.paste(L, (l, t), L)


def circ(d, P, x, y, R, **kw):
    X, Y = P(x, y)
    R *= SS
    d.ellipse([X - R, Y - R, X + R, Y + R], **kw)


def background(W, H, C, path=None):
    if path and Path(path).exists():
        im = Image.open(path).convert("RGB")
        s = max(W / im.width, H / im.height)
        im = im.resize((math.ceil(im.width * s), math.ceil(im.height * s)), Image.LANCZOS)
        l, t = (im.width - W) // 2, (im.height - H) // 2
        return im.crop((l, t, l + W, t + H))
    img = Image.new("RGB", (W, H), rgb(C["bg"]))               # same base as make_cards.py
    glow = Image.radial_gradient("L").resize((W, H), Image.BICUBIC)
    glow = ImageChops.invert(glow).point(lambda v: int(max(0, v - 90) * 0.16))
    return Image.composite(Image.new("RGB", (W, H), rgb(C["text"])), img, glow)


def node_xs(W, n, rtl=True, span=(0.24, 0.76)):
    xs = [W * (span[0] + (span[1] - span[0]) * i / max(1, n - 1)) for i in range(n)]
    return xs[::-1] if rtl else xs


def draw_nodes(fr, C, xs, cy, r, states, line_to=None):
    """states[i] = (kind, p): kind off|dim|on|active, p = pulse progress 0..1 or None."""
    W = fr.size[0]
    lw = max(2, round(r * 0.14)) * SS

    def fn(d, P):
        d.line([P(xs[0], cy), P(xs[-1], cy)], fill=rgb(C["text"], 70), width=lw)
        if line_to is not None:
            d.line([P(xs[0], cy), P(line_to, cy)], fill=rgb(C["accent"], 255), width=lw)
        for x, (kind, p) in zip(xs, states):
            pulsing = p is not None and p < 1 and (p > 0 or kind == "active")
            s = 1 + 0.25 * bump(p) if pulsing else 1.0
            if pulsing:   # halo grows 1.2r -> 1.9r and fades to the resting ring (active) or to nothing
                e, end = ease_out(p), (110 if kind == "active" else 0)
                circ(d, P, x, cy, r * (1.2 + 0.7 * e), outline=rgb(C["accent"], 220 + (end - 220) * e), width=lw)
            elif kind == "active":
                circ(d, P, x, cy, r * 1.9, outline=rgb(C["accent"], 110), width=lw)
            if kind == "off":
                circ(d, P, x, cy, r * s, fill=rgb(C["bg"], 255), outline=rgb(C["text"], 110), width=lw)
            elif kind == "dim":
                circ(d, P, x, cy, r * 0.78 * s, fill=mix(C["accent"], C["bg"], 0.55))
            else:
                circ(d, P, x, cy, r * s, fill=rgb(C["accent"], 255))
    shapes(fr, (0, cy - 3 * r, W, cy + 3 * r), fn)


# ------------------------------------------------------------------ presets
# each preset: (W, H, C, a, P) -> (draw(frame, t), time the animation ends)
def p_counter_slide(W, H, C, a, P):
    lo, hi, step = int(P["count_from"]), int(P["count_to"]), P["step"]
    digits = {n: text_layer(str(n), 0.40 * H, C["accent"], weight="ExtraBold") for n in range(lo, hi + 1)}
    title = text_layer(a.text, 0.095 * H, C["text"], C["accent"], a.keyword, max_w=(1 - 2 * SAFE) * W)
    sub = text_layer(a.sub, 0.05 * H, C["text"], max_w=(1 - 2 * SAFE) * W) if a.sub else None
    t_end, ty = (hi - lo + 1) * step, 0.72 * H

    def draw(fr, t):
        i = min(int(t / step), hi - lo)
        p = ease_out(prog(t, i * step, P["pop"]))
        put(fr, digits[lo + i], W / 2, 0.38 * H, alpha=p if i == 0 else 1.0, scale=1.2 - 0.2 * p)
        p = ease_out(prog(t, t_end, P["slide"]))
        put(fr, title, W / 2, ty, alpha=p, dx=(1 - p) * 0.10 * W)
        u = ease_out(prog(t, t_end + 0.15, P["slide"]))
        if u > 0:   # accent underline grows from the right (RTL start)
            right, y = W / 2 + title.width / 2, ty + title.height / 2 + 0.03 * H
            ImageDraw.Draw(fr).rectangle([right - title.width * 0.35 * u, y, right, y + max(2, 0.007 * H)],
                                         fill=rgb(C["accent"]))
        if sub:
            q = ease_out(prog(t, t_end + 0.5, 0.3))
            put(fr, sub, W / 2, 0.84 * H, alpha=q, dy=(1 - q) * 0.03 * H)
    return draw, t_end + P["slide"] + 0.15


def p_pulse_progress(W, H, C, a, P):
    n = int(P["nodes"])
    xs, r, cy = node_xs(W, n, P["direction"] == "rtl"), 0.03 * H, 0.40 * H
    title = text_layer(a.text, 0.085 * H, C["text"], C["accent"], a.keyword, max_w=(1 - 2 * SAFE) * W)
    st, step = P["start"], P["step"]

    def draw(fr, t):
        k = min(int((t - st) // step), n - 1) if t >= st else -1
        states = [("dim", None) if i < k else ("active", prog(t, st + i * step, P["pulse"])) if i == k
                  else ("off", None) for i in range(n)]
        line_to = None
        if k == 0:
            line_to = xs[0]
        elif k > 0:
            line_to = xs[k - 1] + (xs[k] - xs[k - 1]) * ease_out(prog(t, st + k * step, P["pulse"]))
        draw_nodes(fr, C, xs, cy, r, states, line_to)
        p = ease_out(prog(t, P["text_at"], 0.5))
        put(fr, title, W / 2, 0.70 * H, alpha=p, dy=(1 - p) * 0.04 * H)
    return draw, st + (n - 1) * step + P["pulse"]


def p_fill_bar(W, H, C, a, P):
    x0, x1, cy, bh = 0.14 * W, 0.86 * W, 0.44 * H, 0.15 * H
    nb, rtl = int(P["bars"]), P["direction"] == "rtl"
    amps = [0.18 + 0.82 * abs(math.sin(i * 0.37) * math.cos(i * 0.113 + 0.6)) for i in range(nb)]
    title = text_layer(a.text, 0.085 * H, C["text"], C["accent"], a.keyword, max_w=(1 - 2 * SAFE) * W)
    st, dur, fl = P["start"], P["fill"], P["flash"]
    thin = max(2, round(0.003 * H)) * SS

    def draw(fr, t):
        e = ease_out_quad(prog(t, st, dur))
        front = x1 - (x1 - x0) * e if rtl else x0 + (x1 - x0) * e
        end_x, done = (x0 if rtl else x1), t >= st + dur
        f = bump(prog(t, st + dur, fl))

        def fn(d, Pm):
            d.rounded_rectangle([Pm(x0 - 0.012 * W, cy - bh / 2 - 0.02 * H), Pm(x1 + 0.012 * W, cy + bh / 2 + 0.02 * H)],
                                radius=0.02 * H * SS, outline=rgb(C["text"], 60), width=thin)
            bw = (x1 - x0) / nb
            for i, A in enumerate(amps):
                xc = x1 - (i + 0.5) * bw if rtl else x0 + (i + 0.5) * bw
                on = xc >= front if rtl else xc <= front
                h = bh / 2 * A
                d.rounded_rectangle([Pm(xc - bw * 0.3, cy - h), Pm(xc + bw * 0.3, cy + h)], radius=bw * 0.3 * SS,
                                    fill=rgb(C["accent"], 255) if on else rgb(C["text"], 38))
            mh = bh * 0.75 + 0.02 * H
            mc = rgb(C["accent"], 255) if done else rgb(C["text"], 230)
            if f > 0:
                circ(d, Pm, end_x, cy - mh, 0.018 * H * (1 + 1.5 * f), fill=rgb(C["accent"], 120 * f))
            d.line([Pm(end_x, cy - mh), Pm(end_x, cy + mh)], fill=mc, width=max(2, round(0.005 * H)) * SS)
            circ(d, Pm, end_x, cy - mh, 0.012 * H * (1 + 0.4 * f), fill=mc)
            if 0 < e < 1:   # playhead
                d.line([Pm(front, cy - bh * 0.62), Pm(front, cy + bh * 0.62)], fill=rgb(C["text"], 230), width=thin)
        shapes(fr, (x0 - 0.06 * W, cy - bh - 0.07 * H, x1 + 0.06 * W, cy + bh), fn)
        lab = text_layer(f"{P['count_to'] * e:.1f} {P['unit']}".strip(), 0.055 * H,
                         C["accent"] if done else C["text"])
        put(fr, lab, min(max(front, x0 + lab.width / 2), x1 - lab.width / 2), cy - bh / 2 - 0.15 * H)
        p = ease_out(prog(t, P["text_at"], 0.5))
        put(fr, title, W / 2, 0.72 * H, alpha=p, dy=(1 - p) * 0.04 * H)
    return draw, st + dur + fl


def p_pulse_all_slide(W, H, C, a, P):
    n = int(P["nodes"])
    xs, r, cy = node_xs(W, n, P["direction"] == "rtl"), 0.03 * H, 0.34 * H
    title = text_layer(a.text, 0.10 * H, C["text"], C["accent"], a.keyword, max_w=(1 - 2 * SAFE) * W)
    sub = text_layer(a.sub, 0.055 * H, C["text"], max_w=(1 - 2 * SAFE) * W) if a.sub else None

    def draw(fr, t):
        p = prog(t, P["pulse_at"], P["pulse"])
        draw_nodes(fr, C, xs, cy, r, [("on", p)] * n, xs[-1])
        q = ease_out(prog(t, P["slide_at"], P["slide"]))
        put(fr, title, W / 2, 0.56 * H, alpha=q, dx=(1 - q) * 0.10 * W)
        if sub:
            s = ease_out(prog(t, P["sub_at"], P["sub_fade"]))
            put(fr, sub, W / 2, 0.70 * H, alpha=s, dy=(1 - s) * 0.02 * H)
    return draw, P["sub_at"] + P["sub_fade"]


def p_title(W, H, C, a, P):
    title = text_layer(a.text, 0.10 * H, C["text"], C["accent"], a.keyword, max_w=(1 - 2 * SAFE) * W)
    sub = text_layer(a.sub, 0.055 * H, C["text"], max_w=(1 - 2 * SAFE) * W) if a.sub else None

    def draw(fr, t):
        q = ease_out(prog(t, P["slide_at"], P["slide"]))
        put(fr, title, W / 2, 0.46 * H, alpha=q, dx=(1 - q) * 0.10 * W)
        if sub:
            s = ease_out(prog(t, P["sub_at"], P["sub_fade"]))
            put(fr, sub, W / 2, 0.60 * H, alpha=s, dy=(1 - s) * 0.03 * H)
    return draw, max(P["slide_at"] + P["slide"], P["sub_at"] + P["sub_fade"])


def p_words(W, H, C, a, P):
    words, kw = a.text.split(), set((a.keyword or "").split())
    px = 0.085 * H
    for _ in range(2):
        f = font("Bold", px)
        adv, sp = [f.getlength(w, **AR) for w in words], f.getlength(" ", **AR)
        tot = sum(adv) + sp * (len(words) - 1)
        if tot <= (1 - 2 * SAFE) * W:
            break
        px *= (1 - 2 * SAFE) * W / tot * 0.98
    layers = [text_layer(w, px, C["accent"] if w in kw else C["text"], tight=False) for w in words]
    xs, xr = [], W / 2 + tot / 2
    for w in adv:                  # RTL: first word on the right
        xs.append(xr - w / 2)
        xr -= w + sp

    def draw(fr, t):
        for i, (L, x) in enumerate(zip(layers, xs)):
            p = ease_out(prog(t, P["start"] + i * P["stagger"], P["fade"]))
            put(fr, L, x, 0.5 * H, alpha=p, dy=(1 - p) * 0.04 * H)
    return draw, P["start"] + (len(words) - 1) * P["stagger"] + P["fade"]


PRESETS = {
    "counter_slide": (p_counter_slide, dict(count_from=1, count_to=5, step=0.3, pop=0.18, slide=0.4)),
    "pulse_progress": (p_pulse_progress, dict(nodes=5, direction="rtl", start=0.2, step=0.9, pulse=0.3, text_at=0.3)),
    "fill_bar": (p_fill_bar, dict(direction="rtl", start=0.2, fill=4.0, flash=0.3, count_to=60.0, unit="ث",
                                  bars=64, text_at=0.3)),
    "pulse_all_slide": (p_pulse_all_slide, dict(nodes=5, direction="rtl", pulse_at=0.1, pulse=0.4, slide_at=0.6,
                                                slide=0.4, sub_at=1.1, sub_fade=0.3)),
    "title": (p_title, dict(slide_at=0.1, slide=0.4, sub_at=0.6, sub_fade=0.3)),
    "words": (p_words, dict(start=0.1, stagger=0.12, fade=0.35)),
}
ALIASES = {"counter+slide_in": "counter_slide", "pulse_all+slide_in": "pulse_all_slide", "slide_in": "title",
           "fade_up": "words", "pulse": "pulse_progress", "counter": "counter_slide"}


# ------------------------------------------------------------------- render
def coerce(v, ref):
    if isinstance(ref, int) and not isinstance(ref, bool):
        return int(float(v))
    if isinstance(ref, float):
        return float(v)
    return v


def render(out, W, H, fps, dur, bg, draw):
    n = round(dur * fps)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-", "-frames:v", str(n), "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            fr = bg.copy()
            draw(fr, i / fps)
            ff.stdin.write(fr.tobytes())
    finally:
        ff.stdin.close()
    if ff.wait():
        sys.exit(f"ffmpeg failed for {out}")
    return n


def job(kind, a, P, W, H, fps, C, out, bg_path):
    kind = ALIASES.get(kind, kind)
    if kind not in PRESETS:
        sys.exit(f"unknown motion type {kind!r}; choose from {sorted(PRESETS)} or {sorted(ALIASES)}")
    fn, defaults = PRESETS[kind]
    params = dict(defaults)
    for k, v in P.items():
        if k in params:
            params[k] = coerce(v, defaults[k])
    draw, t_anim = fn(W, H, C, a, params)
    if t_anim > a.duration + 1e-6:
        print(f"WARN {out.name}: animation ends at {t_anim:.2f}s > duration {a.duration}s", file=sys.stderr)
    t0 = time.time()
    n = render(out, W, H, fps, a.duration, background(W, H, C, bg_path), draw)
    print(f"{out}: {kind} {W}x{H}@{fps} {n} frames = {n / fps:.3f}s, anim ends {t_anim:.2f}s, "
          f"bg={'image' if bg_path and Path(bg_path).exists() else 'built-in'}, {time.time() - t0:.1f}s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--timeline", help="timeline.json; renders scenes that have a 'motion' block")
    ap.add_argument("--scene", action="append", help="scene id (repeatable) or 'all'")
    ap.add_argument("--type", help="preset or alias (stand-alone mode)")
    ap.add_argument("--text", default="")
    ap.add_argument("--keyword")
    ap.add_argument("--sub")
    ap.add_argument("--duration", type=float)
    ap.add_argument("--out")
    ap.add_argument("--bg", help="background image (cover-fit); default: built-in brand base")
    ap.add_argument("--size", help="WxH, e.g. 1920x1080 or 3840x2160")
    ap.add_argument("--fps", type=int)
    ap.add_argument("--colors", help="bg,accent,text hex")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="override a preset param")
    a = ap.parse_args()
    sets = dict(s.split("=", 1) for s in a.set)
    C = dict(BRAND)
    W, H, fps = 1920, 1080, 30
    if a.timeline:
        tl = json.loads(Path(a.timeline).read_text(encoding="utf-8"))
        root = Path(a.timeline).resolve().parent
        st = tl.get("style", {})
        C.update({k: st[s] for k, s in (("bg", "background"), ("accent", "accent"), ("text", "text_color")) if s in st})
        W, H = tl.get("resolution", [W, H])
        fps = tl.get("fps", fps)
    if a.colors:
        C.update(zip(("bg", "accent", "text"), a.colors.split(",")))
    if a.size:
        W, H = map(int, a.size.lower().split("x"))
    fps = a.fps or fps
    if a.timeline:
        ids = a.scene or ["all"]
        scenes = [s for s in tl["scenes"] if "motion" in s and ("all" in ids or s["id"] in ids)]
        missing = set(ids) - {"all"} - {s["id"] for s in scenes}
        if missing:
            sys.exit(f"no motion scene(s) {sorted(missing)} in {a.timeline}")
        for s in scenes:
            m = s["motion"]
            if "duration" not in s:
                sys.exit(f"{s['id']}: motion scenes need an explicit duration")
            ns = SimpleNamespace(text=s.get("card_text", ""), keyword=s.get("keyword"), sub=s.get("sub_text"),
                                 duration=float(s["duration"]))
            out = root / s.get("background", f"media/{s['id']}.mp4")
            bg = a.bg or (root / m["base"] if m.get("base") else None)
            job(m["type"], ns, {**m, **sets}, W, H, fps, C, out, bg)
    else:
        if not (a.type and a.out and a.duration):
            ap.error("stand-alone mode needs --type, --out and --duration (or use --timeline)")
        ns = SimpleNamespace(text=a.text, keyword=a.keyword, sub=a.sub, duration=a.duration)
        job(a.type, ns, sets, W, H, fps, C, Path(a.out), a.bg)


if __name__ == "__main__":
    main()
