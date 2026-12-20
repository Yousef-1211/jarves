#!/usr/bin/env python3
"""make_shots.py - day08 motion: shots.csv + plates/layout.json + props/props.json -> shNN.json -> media/shNN.mp4
1920x1080 (3840x2160 with --scale 2), 30 fps, frames = round(dur*30). Renderer + action library: pipeline/anim.py.
  python3 make_shots.py                       # every shot, 4 cores
  python3 make_shots.py --only sh05,sh09      # some shots
  python3 make_shots.py --dry                 # build every spec (rules + warnings), no render
  python3 make_shots.py --check               # build/check_strips.png = start/mid/end frame of every shot
  python3 make_shots.py --scale 2 --only sh16,sh23 --max-dur 5 --out A.mp4,B.mp4     # 4K
Rules: one framing (plate + zoom within 0.15) used by more than 3 shots -> error; actor on screen < 378 px -> warning.
--scale 2: the world stays in 1080p units; each sprite is swapped for its hi-res twin (chars_4k/, chars_4k/props,
<plate>_4k.png, <closeup>_4k.png) drawn at half size, so pivots and layout stay the same, only pixel density doubles.
fx: leaves, fireflies, waves (foam on the water line, drawn into the plate under the actors), sunglare, wind
(streaks + gusts + scarf flutter), glow, petals, fade_in/out, text; lantern -> moving warm light.
closeup:hana_eyes = hana_eyes_<face> + blinks (2 frames every 2-4 s, or the note's times) + look_l/look_r from the note.
closeup:kaito_face / hana_hand with no drawing = the rig itself, big, over a blurred copy of the previous plate.
"""
import argparse, csv, io, json, math, os, re, subprocess, sys, time, traceback
from multiprocessing import Pool
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = Path(__file__).resolve().parent
DAY = HERE.parents[1]
sys.path.insert(0, str(DAY.parents[1] / "pipeline"))
import anim

DES = getattr(anim, "DES7", anim.DES)
MED, FPS, W, H = DAY / "media", 30, 1920, 1080
CH = MED / "chars"
H_CHAR = {"hana": 696, "kaito": 716, "pip": 696}; H2F = {"hana": 379, "kaito": 407, "pip": 107}; THIGH = {"hana": 175, "kaito": 190, "pip": 0}
LAYOUT = json.loads((MED / "plates/layout.json").read_text())
PROPS = json.loads((MED / "props/props.json").read_text())
ROWS = {r["id"]: r for r in csv.DictReader(open(DAY / "shots.csv", encoding="utf-8"))}
IDS = list(ROWS)
DOLLY = sorted((MED / "plates/beach_dolly").glob("*.png"))
TEXT_T = {"sh01": (1.5, 6.0), "sh28": (5.0, 1e9)}
FADE = {"sh28": 1.6}  # 3.0 made >1 s of black on the dark dusk plate (qa fail)
GUST = {}
FF_T = {"sh24": 4.0, "sh26": 1.0}
GLARE_FADE = {"sh22": [5.0, 8.0]}
SCARF_FLY = {}   # day08 leftovers cleared for day09
SCARF_FAR = set()
MIN_PX, MIN_H = 80.0, 378.0
_m = re.search(r"seat top at x=(\d+) y=(\d+)", LAYOUT.get("rock", {}).get("note", ""))
ROCK_SEAT = (float(_m.group(1)), float(_m.group(2))) if _m else (1018.0, 607.0)
ORDER = {"grade": 0, "shadow": 1, "sunglare": 2, "lamp": 2, "glow": 2, "waves": 3, "leaves": 4, "petals": 4, "fireflies": 4,
         "rain": 5, "wind": 5, "speedlines": 6, "text": 7, "flash": 8, "fade_in": 9, "fade_out": 9}
HIRES = {"on": False}


# ---------- hi-res sprite swap (4K: same 1080p world, double pixel density) ----------
def _hi_path(p):
    p = Path(p)
    try: parts = p.resolve().relative_to(MED).parts
    except ValueError: return None
    if parts[0] == "chars": q = MED / "chars_4k" / Path(*parts[1:])
    elif parts[0] == "props": q = MED / "chars_4k" / "props" / Path(*parts[1:])
    elif parts[0] in ("plates", "closeups", "shots") and p.suffix == ".png": q = p.with_name(p.stem + "_4k.png")
    else: return None
    return q if q.exists() else None


_sprite_init0 = anim.Sprite.__init__
def _sprite_init(s, path, k):
    q = _hi_path(path) if HIRES["on"] else None
    if q is None:
        _sprite_init0(s, path, k); s.wsc = None; return
    w1, h1 = Image.open(path).size; im = Image.open(q).convert("RGBA")
    s.size, s.k = (w1, h1), k
    s.alpha = np.asarray(im.resize((w1, h1), Image.BILINEAR))[:, :, 3]
    s.full = im.convert("RGBa"); s.small, s.ks = s.full, 1.0
    s.wsc = (w1 / im.width, h1 / im.height)
anim.Sprite.__init__ = _sprite_init
_blit0 = anim.blit
def _blit(fr, sp, M):
    w = getattr(sp, "wsc", None)
    return _blit0(fr, sp, M @ anim.S(w[0], w[1]) if w else M)
anim.blit = _blit


def _cl(v): return max(0.0, min(1.0, v))


def parse_cam(s):
    d = {"zoom": 1.0, "pan": 0.0, "rot": 0.0}
    for kv in (s or "").split(";"):
        if "=" in kv: k, v = kv.split("=", 1); d[k.strip()] = float(v)
    return d


def parse_actor(s):
    head, *kv = s.strip().split(":"); name, _, view = head.partition("@")
    d = {"char": name.strip(), "view": view.strip() or "side", "x": 960.0, "scale": 1.0}
    for q in kv:
        if "=" in q: k, v = q.split("=", 1); d[k.strip()] = float(v)
    return d


NUM = r"([0-9]+(?:\.[0-9]+)?)"
COMIC_POST = ("sweat", "tears", "anger_vein", "sparkle", "stars", "dust", "flour_cloud", "splat", "smoke", "confetti")
ANTV = ("jump", "run", "fall", "slip", "recoil", "facepalm", "shake_head", "sneak", "stir", "sit", "moon_jump", "trip", "kneel")


def check_framing():
    """day09: repetition is counted by closeup TYPE (eyes / face / hand), max 2 per chapter; plate+zoom repeats only noted"""
    rows, errs, ch, cnt = list(ROWS.values()), [], 0, {}
    for r in rows:
        if (r.get("text") or "").strip() and r["id"] != IDS[0] and r["text"].strip() != "النهاية": ch += 1
        if r["plate"].startswith("closeup:"):
            nm = r["plate"].split(":", 1)[1]; ty = "eyes" if "eyes" in nm else "hand" if "hand" in nm else "face"
            cnt.setdefault((ch, ty), []).append(r["id"])
    errs = [f"chapter {c} {ty}: {','.join(v)}" for (c, ty), v in sorted(cnt.items()) if len(v) > 2]
    if errs: print("FRAMING WARN (more than 2 closeups of one type in a chapter; shots.csv is the writer's): " + "; ".join(errs))


def fx_time(note, name, d0, d1):
    """(t0, t1) of an fx from the note: '<fx> ... A-B', '<fx> ... عند/من X', 'عند X ث ... <fx>', end by '<fx> ... حتى Y'"""
    m = re.search(name + r"[^.،]{0,40}?" + NUM + r"\s*-\s*" + NUM, note)
    if m: return float(m.group(1)), float(m.group(2))
    t0, t1 = d0, d1
    m = re.search(name + r"[^.،]{0,30}?(?:عند|من)\s*" + NUM, note) or re.search(r"عند\s*" + NUM + r"\s*ث[^.،]{0,40}?" + name, note)
    if m: t0 = float(m.group(1))
    m = re.search(name + r"[^.،]{0,25}?حتى\s*" + NUM, note)
    if m: t1 = float(m.group(1))
    return t0, t1


def face_time(note, face):
    if not face or face == "calm": return 0.0
    m = re.search(r"عند\s*" + NUM + r"\s*ث[^.،]{0,40}?" + face, note) or re.search(face + r"[^.،]{0,25}?عند\s*" + NUM, note)
    return float(m.group(1)) if m else 0.0


def text_time(note, dur):
    m = re.search(r"عنوان[^.]{0,25}?(?:من|عند)\s*" + NUM + r"[^.]{0,30}?(?:إلى|عند)\s*" + NUM, note)
    return (float(m.group(1)), float(m.group(2))) if m else (0.8, dur - 0.8)


def anchors_for(seq, note):
    """note timings -> {action index: (start, anticipation)}: 'anticipation A-B' (in order), '<verb> عند/من X', 'impact عند X' for recoil"""
    out, sdur, k = {}, None, 0
    ants = [(float(x), float(y)) for x, y in re.findall(r"anticipation\s*" + NUM + r"\s*-\s*" + NUM, note)]
    for i, q in enumerate(seq):
        nm = q.split(":")[0]
        if nm not in ANTV: continue
        if nm == "sit":
            mm = re.search(r"الجلوس يبدأ عند\s*" + NUM, note)
            if mm: out[i] = (float(mm.group(1)), None)
            mm = re.search(r"يستغرق\s*" + NUM, note)
            if mm: sdur = float(mm.group(1))
            continue
        mm = re.search(r"\b" + nm + r"\b[^.،]{0,12}?(?:عند|من)\s*" + NUM, note)
        if k < len(ants) and (not mm or abs(ants[k][1] - float(mm.group(1))) < 0.6):
            out[i] = (ants[k][0], max(0.05, ants[k][1] - ants[k][0])); k += 1
        elif mm: out[i] = (max(0.0, float(mm.group(1)) - anim.ANT.get(nm, 0.2)), None)
        elif nm == "recoil":
            mm = re.search(r"impact عند\s*" + NUM, note)
            if mm: out[i] = (max(0.0, float(mm.group(1)) - 0.1), None)
    return out, sdur


def seat_kind(plate): return "chair" if LAYOUT.get(plate, {}).get("seats") else "floor"   # day10: layout seats


def act_extra(sid, plate, act_s, bf, note):
    seq = [q for q in act_s.split("+") if q and not q.startswith("hold:")] or ["idle"]
    anc, sdur = anchors_for(seq, note); seated = None
    if "sit" not in [q.split(":")[0] for q in seq] and not any(q.startswith("walk_in") for q in seq):
        if re.search(r"جالس|متربع", note[:90]) or (plate == "balcony" and int(sid[2:]) >= 72): seated = seat_kind(plate)
    return dict(anchors=anc, seated=seated, seat=seat_kind(plate), face_t0=face_time(note, bf), sit_dur=sdur)


def apron_on(sid, plate):   # the apron is put on in sh05 (script) and worn in the kitchen only
    return int(sid[2:]) >= 5 and plate.startswith(("kitchen", "counter", "oven"))


def face_switch(sid, name, face, dur, note):
    """drawn face closeup <name>_<face>.png (switch time from the note, calm before), blinks on calm/smile"""
    ex = lambda f: (MED / "closeups" / f"{name}_{f}.png").exists()
    if not ex("calm"):
        if (MED / "closeups" / f"{name}.png").exists(): return [[0.0, f"media/closeups/{name}.png"]]   # hand inserts: one drawn image
        fs = sorted(q.stem[len(name) + 1:] for q in (MED / "closeups").glob(f"{name}_*.png"))   # day10 pip_face: no calm
        return [[0.0, f"media/closeups/{name}_{face if face in fs else fs[0]}.png"]]
    face = face if face and ex(face) else "calm"; ft = face_time(note, face)
    rng = np.random.default_rng(int(sid[2:])); blinks, tb = [], rng.uniform(0.8, 1.6)
    while tb < dur - 0.3: blinks.append(tb); tb += rng.uniform(2.0, 3.5)
    blinks += [float(x) for x in re.findall(r"رمشة?\s*(?:ثانية\s*)?عند\s*" + NUM, note)]
    sw, last = [], None
    for k in range(int(round(dur * FPS))):
        t = k / FPS; img = face if t >= ft - 1e-6 else "calm"
        if img in ("calm", "smile") and ex("blink") and any(b - 1e-6 <= t < b + 2 / FPS for b in blinks): img = "blink"
        if img != last: sw.append([round(t, 4), f"media/closeups/{name}_{img}.png"]); last = img
    return sw


def _star4(x, y, q): return [(x, y - q), (x + .22 * q, y - .22 * q), (x + q, y), (x + .22 * q, y + .22 * q), (x, y + q), (x - .22 * q, y + .22 * q), (x - q, y), (x - .22 * q, y - .22 * q)]


def wind_str(g, t):
    if not g: return 0.0
    t0, v = g[0], g[1]
    if t0 is not None and t >= t0: u = t - t0; v += 1.1 * min(1.0, u / 0.3) * math.exp(-max(0.0, u - 0.3) / 2.2)
    return v


_PL = {}
def plate_info(plate):
    """water line (sand below, sea above: jump of R-B going down) and sun (brightest blob) in plate px"""
    if plate in _PL: return _PL[plate]
    p = MED / "plates" / f"{plate}.png"
    if plate == "beach_dolly": p = DOLLY[0] if DOLLY else None
    info = {"water": 0.62 * H, "sun": [0.7 * W, 0.45 * H]}
    if p is not None and p.exists():
        a = np.asarray(Image.open(p).convert("RGB").resize((480, 270)), np.float32)
        fy = LAYOUT.get(plate, {}).get("floor_y", 0.9 * H) / 4
        rb = np.median(a[..., 0] - a[..., 2], axis=1)
        lo, hi = int(0.35 * 270), int(min(fy, 0.95 * 270))
        if hi - lo > 6:
            d = np.convolve(np.diff(rb), np.ones(3) / 3, "same"); i = lo + int(np.argmax(d[lo:hi])); info["water"] = float((i + 1.5) * 4)
        L = a.sum(2) / 3; L[int(0.85 * 270):] = 0
        Ls = np.asarray(Image.fromarray(np.clip(L, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4)), np.float32)
        y, x = np.unravel_index(int(np.argmax(Ls)), Ls.shape); info["sun"] = [float(x * 4 + 2), float(y * 4 + 2)]
    _PL[plate] = info; print(f"  {plate}: water y={info['water']:.0f} sun={info['sun']}", flush=True)
    return info


def plate_cam(cam, dur, focus_x, aim_y):
    z0 = max(cam["zoom"], 1.0); pan = cam["pan"]
    if pan: z0 = max(z0, W / (W - abs(pan)))
    z1 = z0 * (1.06 if dur >= 6.5 else 1.035 if dur >= 5 else 1.015)
    c0 = 960.0 if focus_x is None or z0 < 1.15 else 0.4 * 960 + 0.6 * focus_x
    lo, hi = 960 / z0 + abs(pan) / 2, W - 960 / z0 - abs(pan) / 2
    c0 = min(max(c0, lo), hi) if lo <= hi else 960.0
    cy = 540.0 if aim_y is None else aim_y
    k0 = {"t": 0, "x": round(c0 - pan / 2 - 960, 2), "y": round(cy, 2), "zoom": round(z0, 4)}
    k1 = {"t": dur, "x": round(c0 + pan / 2 - 960, 2), "y": round(cy, 2), "zoom": round(z1, 4), "ease": "io"}
    if cam["rot"]: k0["rot"] = k1["rot"] = cam["rot"]
    return [k0, k1]


def visible(cam):
    xs = []
    for k in cam:
        z = k.get("zoom", 1.0); cx = min(max(k["x"] + 960, 960 / z), W - 960 / z); xs += [cx - 960 / z, cx + 960 / z]
    return (min(xs), max(xs))


def close_cam(wh, cam, dur, pulse):
    w, h = wh; zc = max(W / w, H / h) * max(1.0, cam["zoom"]); keys = []
    for k in range(int(round(dur * 30)) + 1):
        t = k / 30; u = anim.ease(t / dur)
        kk = {"t": round(t, 4), "ease": "linear", "x": round(w / 2 - 960 + 16 * (u - 0.5), 2), "y": round(h / 2 - 8 * (u - 0.5), 2),
              "zoom": round(zc * (1 + 0.05 * u + pulse(t)), 5)}
        if cam["rot"]: kk["rot"] = cam["rot"]
        keys.append(kk)
    return keys


def close_img(name, face, act, note):
    cand = []
    if name.startswith("kaito_face"):
        if act in ("laugh", "shock", "talk", "smile"): cand.append(f"kaito_face_{act}")
        if face and face != "calm": cand.append(f"kaito_face_{face}")
    if name == "hana_hand":
        if act == "point": cand.append("hana_hand_point")
        if "fist" in note: cand.append("hana_hand_fist")
    for c in cand + [name]:
        if (MED / "closeups" / f"{c}.png").exists(): return f"media/closeups/{c}.png"
    raise FileNotFoundError(name)


def eyes_switch(sid, face, dur, note):
    """hana_eyes_<face> + blink (2 frames, 3 if the note says so) + look_l/look_r windows parsed from the note"""
    fc = {"wide_shock": "shock", "big_laugh": "laugh", "embarrassed": "smile"}.get(face, face) if face else "calm"
    fc = fc if fc in ("calm", "smile", "laugh", "shock") else "calm"
    nf = 3 if "ثلاثة إطارات" in note else 2
    if "بلا رمش" in note: blinks = []
    else:
        blinks = [float(x.rstrip(".")) for x in re.findall(r"رمشة?\s*عند\s*([0-9.]+)", note) + re.findall(r"وأخرى\s*عند\s*([0-9.]+)", note)]
        if not blinks:
            rng = np.random.default_rng(int(sid[2:])); tb = rng.uniform(1.0, 2.0)
            while tb < dur - 0.3: blinks.append(round(tb, 2)); tb += rng.uniform(2.0, 4.0)
    found = [(mm.group(1), float(mm.group(2).rstrip(".")) if mm.group(2) else None)
             for mm in re.finditer(r"(look_[lr])\)?\s*(?:عند\s*([0-9.]+))?", note)]
    looks = []
    for j, (lk, tt) in enumerate(found):
        if tt is None: tt = 0.4 if not looks else looks[-1][0] + 0.8
        looks.append([tt, dur + 1, lk])
    for j in range(len(looks) - 1): looks[j][1] = looks[j + 1][0]
    if looks and "ثم تعود" in note: looks[-1][1] = looks[-1][0] + 1.2
    if not found and dur >= 5.0: looks = [[0.45 * dur, 0.72 * dur, "look_r"]]
    sw, last = [], None
    for k in range(int(round(dur * FPS))):
        t = k / FPS; img = fc
        for a0, a1, lk in looks:
            if a0 <= t < a1: img = lk
        for tb in blinks:
            if tb - 1e-6 <= t < tb + nf / FPS - 1e-6: img = "blink"
        if img != last: sw.append([round(t, 4), f"media/closeups/hana_eyes_{img}.png"]); last = img
    return sw


def prev_plate(sid):
    for j in range(IDS.index(sid) - 1, -1, -1):
        p = ROWS[IDS[j]]["plate"]
        if not p.startswith("closeup:"): return p
    return "forest_eye"


def _save_atomic(im, out):
    tmp = out.with_name(f".{out.stem}.{os.getpid()}.png"); im.save(tmp); tmp.replace(out)


def blur_bg(plate, scale):
    out = HERE / f"_blur_{plate}.png"
    src = MED / "plates" / f"{plate}.png"
    if plate == "beach_dolly" or not src.exists(): src = DOLLY[0]
    if not out.exists():
        _save_atomic(ImageEnhance.Brightness(Image.open(src).convert("RGB").filter(ImageFilter.GaussianBlur(14))).enhance(0.93), out)
    o4 = HERE / f"_blur_{plate}_4k.png"
    if scale >= 2 and not o4.exists():
        s4 = MED / "plates" / f"{plate}_4k.png"
        im = (ImageEnhance.Brightness(Image.open(s4).convert("RGB").filter(ImageFilter.GaussianBlur(28))).enhance(0.93) if s4.exists()
              else Image.open(out).resize((3840, 2160), Image.BICUBIC))
        _save_atomic(im, o4)
    return f"media/shots/{out.name}"


def dolly_dir():
    if len(DOLLY) < 21: return -1
    g = lambda p: np.asarray(Image.open(p).convert("L").resize((480, 270)), np.float32)
    a, b = g(DOLLY[0]), g(DOLLY[20]); ra, rb = a.mean(0) - a.mean(), b.mean(0) - b.mean()
    best = max(range(-80, 81), key=lambda s: float(np.dot(np.roll(ra, s)[90:-90], rb[90:-90])))
    return -1 if best >= 0 else 1


def ensure_dolly():
    global DOLLY
    mp4 = MED / "plates/beach_dolly.mp4"
    if DOLLY or not mp4.exists(): return
    d = HERE / "_dolly"; d.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), str(d / "%04d.png")], check=True)
    DOLLY = sorted(d.glob("*.png")); print("dolly frames from mp4:", len(DOLLY))


def make_blinks():
    """head_blink.png = calm face with the closed eyes of head_laugh (upper diff cluster only)"""
    for d in [q for q in sorted(CH.glob("*/*")) if q.parent.name != "pip"] + sorted((MED / "chars_4k").glob("*/*")):
        c, l, o = d / "head_calm.png", d / "head_laugh.png", d / "head_blink.png"
        if o.exists() or not (c.exists() and l.exists()): continue
        A = np.asarray(Image.open(c).convert("RGBA")).astype(int); B = np.asarray(Image.open(l).convert("RGBA")).astype(int)
        if A.shape != B.shape: continue
        diff = np.abs(A - B).sum(2) > 60; rows = np.nonzero(diff.any(1))[0]
        if len(rows) < 4: continue
        gaps = np.diff(rows); i = int(np.argmax(gaps))
        if gaps[i] < 3: continue
        ys = (rows[i] + rows[i + 1]) // 2; C = A.copy()
        C[:ys] = np.where(diff[:ys, :, None], B[:ys], A[:ys])
        Image.fromarray(C.astype(np.uint8)).save(o)


def make_chair():
    p = HERE / "chair.png"
    if p.exists(): return
    im = Image.new("RGBA", (280, 430), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    wood, dark, seat = (128, 86, 52, 255), (86, 56, 34, 255), 430 - 163
    d.rounded_rectangle([18, 30, 44, seat + 12], 7, fill=dark); d.rounded_rectangle([12, 30, 50, 120], 9, fill=wood)
    d.rounded_rectangle([30, seat + 14, 46, 430], 4, fill=dark); d.rounded_rectangle([236, seat + 14, 252, 430], 4, fill=dark)
    d.rounded_rectangle([14, seat, 266, seat + 20], 6, fill=wood); im.save(p)


def _hpart(ch, at):
    if at["hand"] in ch.parts: return at["hand"]
    return next(n for n in sorted(ch.parts, reverse=True) if n.startswith("hand") or n.startswith("arm_lower"))


def hand_xy(actor, at, t):
    ch = actor.cur(t)[0]; part = _hpart(ch, at)
    if at.get("grip_local"):   # day10 pip claw: grip point inside arm_lower
        q = actor.world(t)[part] @ np.array([at["grip_local"][0], at["grip_local"][1], 1.0]); return float(q[0]), float(q[1])
    return actor.point(t, part, 0.45)


_SG = 1.0 if abs(math.degrees(math.atan2(anim.R(30)[1, 0], anim.R(30)[0, 0])) - 30) < 1e-6 else -1.0
def hand_ang(actor, at, t):
    """engine angle of the hand / claw (prop angle = hand angle + props.json rot[verb], README)"""
    ch, fl = actor.cur(t); m = actor.world(t)[_hpart(ch, at)][:2, :2].copy()
    if fl: m[0] *= -1
    return _SG * math.degrees(math.atan2(m[1, 0], m[0, 0]))


def prop_actor(shot, i, at, S_, z, dur, floor, frm=None):
    act = shot.actors[i]; pr = PROPS[at["prop"]]; rot = DES(at["rot"])
    if "pickup" in at:
        x, _ = hand_xy(act, at, at["pickup"]); gy = pr["grip"][1]
        below = gy if abs(at["rot"]) > 90 else pr["size"][1] - gy
        keys = [{"t": 0, "x": round(x, 2), "y": round(floor - below * S_, 2), "rot": rot, "sx": S_, "sy": S_}]
    else:
        keys, n = [], max(1, int(round((at["t1"] - at["t0"]) * 15)))
        for k in range(n + 1):
            t = min(at["t1"] - 1e-3, at["t0"] + k / 15); x, y = hand_xy(act, at, t); m = 1.0
            if at.get("pop"): m = 0.5 + 0.5 * anim.ease(min(1.0, (t - at["t0"]) / 0.25), "out")
            if frm is not None:
                u = anim.ease(min(1.0, (t - at["t0"]) / 0.35)); x, y = frm[0] + (x - frm[0]) * u, frm[1] + (y - frm[1]) * u
            keys.append({"t": round(t, 4), "ease": "linear", "x": round(x, 2), "y": round(y, 2), "rot": round(rot + hand_ang(act, at, t), 2),
                         "sx": round(S_ * m, 4), "sy": round(S_ * m, 4)})
    return {"image": f"media/props/{pr['file']}", "pivot": pr["grip"], "origin": "pivot", "z": z + 5, "prop": at["prop"],
            "t0": at["t0"], "t1": at["t1"] if at["t1"] < dur - 1e-6 else 1e9, "flip": bool(act.cur(at["t0"] + 1e-3)[1]), "keys": keys}


def flutter(pa, dur):
    ks = pa["keys"]
    if len(ks) == 1:
        t1 = min(pa["t1"], dur); b = ks[0]
        ks = [dict(b, t=round(float(tt), 4), ease="linear") for tt in np.arange(pa["t0"], t1 + 1e-6, 1 / 15)] or ks
    for k in ks:
        t = k["t"]; k["rot"] = round(k.get("rot", 0) + 9 * math.sin(2 * math.pi * 1.7 * t), 2)
        k["sy"] = round(k.get("sy", 1.0) * (1 + 0.06 * math.sin(2 * math.pi * 3.1 * t)), 4)
    pa["keys"] = ks


def scarf_path(z, S_, pts, t0, t1, flip=True):
    """scarf_fly along a path (list of (t, x, y)) with flutter"""
    pr = PROPS["scarf_fly"]; keys = []
    for t, x, y in pts:
        keys.append({"t": round(t, 4), "ease": "linear", "x": round(x, 2), "y": round(y, 2), "rot": round(9 * math.sin(2 * math.pi * 1.5 * t), 2),
                     "sx": round(S_, 4), "sy": round(S_ * (1 + 0.1 * math.sin(2 * math.pi * 2.4 * t)), 4)})
    return {"image": "media/props/scarf_fly.png", "pivot": pr["grip"], "origin": "pivot", "z": z, "prop": "scarf_fly",
            "t0": t0, "t1": t1, "flip": flip, "keys": keys}


def glow_fx(plate, close, info):
    if close: return {"type": "glow", "c": [0.5, -0.1], "rad": 1.0, "col": [255, 226, 180], "strength": 0.3}
    if info and (plate.startswith("beach") or plate == "rock"):
        return {"type": "glow", "c": [info["sun"][0] / W, info["sun"][1] / H], "rad": 0.9, "col": [255, 176, 110], "strength": 0.28}
    if plate == "forest_dusk": return {"type": "glow", "c": [0.5, 0.3], "rad": 1.0, "col": [170, 150, 255], "strength": 0.2}
    return {"type": "glow", "c": [0.85, 0.1], "rad": 1.0, "col": [255, 200, 130], "strength": 0.26}


def build(row, scale=1):
    sid, dur, note = row["id"], float(row["dur"]), row.get("note") or ""
    plate, cam = row["plate"], parse_cam(row["camera"])
    acts = [parse_actor(a) for a in (row["actors"] or "").split("|") if a.strip()]
    actions = (row["action"] or "").split("|"); faces = (row["face"] or "").split("|")
    fxs = [f.strip() for f in (row["fx"] or "").split("+") if f.strip()]
    spec = {"size": [W * scale, H * scale], "fps": FPS, "duration": dur, "actors": [], "fx": [], "post_fx": []}
    post, close = spec["post_fx"], plate.startswith("closeup:")
    name = plate.split(":", 1)[1] if close else None
    rig_close = close and name != "hana_eyes" and not (MED / "closeups" / f"{name}.png").exists() and not (MED / "closeups" / f"{name}_calm.png").exists() and not any((MED / "closeups").glob(f"{name}_*.png"))
    Ss, results, img_wh, floor, info, stage = [], [], (W, H), H, None, (0.0, float(W))
    if close and not rig_close:
        seq = [q for q in (actions[0] if actions else "").split("+") if q and not q.startswith("hold:")] or ["idle"]
        win = anim.act_windows(seq, dur); face = faces[0].strip() if faces else ""
        if name == "hana_eyes": sw = eyes_switch(sid, face, dur, note)
        else: sw = face_switch(sid, name, face, dur, note)
        spec["bg_image"] = sw[0][1]
        if len({p for _, p in sw}) > 1: spec["bg_switch"] = sw
        img_wh = Image.open(DAY / sw[0][1]).size
        def pulse(t):
            v = 0.0
            for q, t0, t1 in win:
                tau = t - t0
                if q.startswith("laugh") and 0 <= tau <= t1 - t0: v += 0.012 * abs(math.sin(2 * math.pi * tau / 0.38))
                if q.startswith("shock") and tau >= 0: v += 0.05 * math.exp(-tau / 0.18)
            return v
        spec["camera"] = close_cam(img_wh, cam, dur, pulse)
        for q, t0, t1 in win:
            if q.startswith("shock"): spec["fx"].append({"type": "shake", "t": round(t0 + 0.03, 3), "dur": 0.5, "amp": 16})
    elif rig_close:   # closeup made from the rig itself, big, over a blurred plate (hi-res sprites)
        HIRES["on"] = True
        bp = prev_plate(sid); info = plate_info(bp); spec["bg_image"] = blur_bg(bp, scale)
        spec["camera"] = [{"t": 0, "x": 0, "y": 540, "zoom": 1.0}, {"t": dur, "x": 0, "y": 540, "zoom": 1.035, "ease": "io"}]
        if cam["rot"]:
            for k in spec["camera"]: k["rot"] = cam["rot"]
        face_shot = name.startswith("kaito_face")
        a = acts[0] if acts else {"char": "kaito" if face_shot else "hana", "view": "front", "x": 960.0, "scale": 1.0}
        nm = a["char"]; S_ = (3.0 if face_shot else 2.4) * max(1.0, cam["zoom"]) ** 0.5
        act_s = actions[0].strip() if actions and actions[0].strip() else "idle"
        bf = faces[0].strip() if faces and faces[0].strip() else "calm"
        views = tuple(v for v in ("side", "q34", "front", "back") if (CH / nm / v / "rig.json").exists())
        mk = lambda x, fl: anim.act(act_s, dur, char=nm, view=a["view"], x=x, floor_y=fl, S=S_, h2f=H2F[nm], thigh=THIGH[nm],
                                    stage=(-6000.0, 8000.0), base_face=bf, hand="open", z=30, views=views)
        r = mk(960.0, 1980.0)
        tmp = Shot7(dict(spec, actors=[r["actor"]], post_fx=[]))
        part = "head" if face_shot else (r["attach"][0]["hand"] if r["attach"] else
                                         next(n for n in tmp.actors[0].cur(dur / 2)[0].parts if n.startswith("hand")))
        px, py = tmp.actors[0].point(dur * 0.5, part, 0.5)
        tx, ty = (960.0, 430.0) if face_shot else (960.0, 560.0)
        r = mk(960.0 + tx - px, 1980.0 + ty - py)
        acts, Ss, results, floor = [a], [S_], [r], 1e5; spec["actors"].append(r["actor"])
    else:
        lay = LAYOUT[plate]; info = plate_info(plate)
        if plate == "beach_dolly":
            fr = [str(p.relative_to(DAY)) for p in DOLLY]; spec["bg_image"] = fr[0]; spec["bg_seq"] = {"frames": fr}
        else: spec["bg_image"] = alarm_plate(plate)
        floor, chh = lay["floor_y"], lay["char_h"]
        for a in acts:   # day10: Pip alone on a ~400 px plate is drawn at scale ~2.3 (note), csv scale kept otherwise
            if a["char"] == "pip" and len(acts) == 1 and a["scale"] == 1.0: a["scale"] = round(min(2.3, max(1.0, 2.3 * 400 / chh)), 3)
        Ss = [max(chh * a["scale"], MIN_PX) / H_CHAR[a["char"]] for a in acts]
        focus = float(np.mean([a["x"] for a in acts])) if acts else None
        aim = floor - 0.55 * max(H_CHAR[a["char"]] * s_ for a, s_ in zip(acts, Ss)) if acts and cam["zoom"] >= 1.15 else None
        spec["camera"] = plate_cam(cam, dur, focus, aim); stage = visible(spec["camera"]); z0 = spec["camera"][0]["zoom"]
        pdir = dolly_dir() if plate == "beach_dolly" else -1
        for i, a in enumerate(acts):
            nm = a["char"]; views = tuple(v for v in ("side", "q34", "front", "back") if (CH / nm / v / "rig.json").exists())
            other = [b["x"] for j, b in enumerate(acts) if j != i]
            act_s = actions[i].strip() if i < len(actions) and actions[i].strip() else "idle"
            hand = "fist" if "fist" in note and ("laugh" in act_s or len(acts) == 1) else "open"
            bf = faces[i].strip() if i < len(faces) and faces[i].strip() else "calm"
            if nm == "pip":
                r = pip_act(sid, act_s, dur, a, floor, Ss[i], bf, note, stage, other, round(10 + 10 * Ss[i] + i, 3), len(spec["actors"]), views)
                results.append(r); spec["actors"].append(r["actor"]); post.extend(r["post"])
                if 311 * Ss[i] * z0 < 0.15 * H: print(f"WARN {sid}: pip {311 * Ss[i] * z0:.0f}px")
                continue
            if "run" in act_s.split("+") and a["view"] != "side": print(f"{sid}: {nm} run -> side"); a["view"] = "side"
            st_ = seat_for(plate, act_s, note, a["x"]); sd_ = None
            if st_: a["x"] = st_[0]; sd_ = ((st_[1] - 26 * Ss[i]) - (floor - H2F[nm] * Ss[i])) / Ss[i]
            hpx = H_CHAR[nm] * Ss[i] * z0
            if hpx < MIN_H: print(f"WARN {sid}: {nm} on screen {hpx:.0f}px < {MIN_H:.0f}px (35% of 1080)")
            fl = floor
            if plate == "rock" and "sit" in act_s.split("+"): fl = ROCK_SEAT[1] + (H2F[nm] - 26 - THIGH[nm] - 15) * Ss[i]
            r = anim.act(act_s, dur, char=nm, view=a["view"], x=a["x"], floor_y=fl, S=Ss[i], h2f=H2F[nm], thigh=THIGH[nm],
                         stage=stage, partner_x=other[0] if other else None, base_face=bf, hand=hand,
                         gait=1.9 if ("يركض" in note or "run" in note) else 1.0, z=round(10 + 10 * Ss[i] + i, 3), views=views, place_dir=pdir, seat_drop=sd_, **act_extra(sid, plate, act_s, bf, note))
            if a["view"] not in views: print(f"{sid}: {nm} has no {a['view']} view -> {r['actor']['view']}")
            suit(sid, plate, note, i, r["actor"])
            if nm == "kaito" and apron_on(sid, plate):
                r["actor"]["show"] = ["apron"]
                if sid == "sh05": r["actor"]["keys"] += [{"t": 0.0, "hide": ["apron"]}, {"t": 1.2, "hide": []}]
            results.append(r); spec["actors"].append(r["actor"])
            for q, t0, t1 in r["windows"]:
                if q.startswith("shock"): spec["fx"].append({"type": "shake", "t": round(t0 + 0.4, 3), "dur": 0.35, "amp": 6})
    wind = "wind" in fxs
    att = [(i, q) for i, r in enumerate(results) for q in r["attach"]]
    for i, q in att: prop_rot(q, actions[i] if i < len(actions) else "")
    sits = [(i, r["sit"]) for i, r in enumerate(results) if r["sit"]]
    if att or sits or sid in SCARF_FLY or sid in SCARF_FAR:
        tmp = Shot7(dict(spec, post_fx=[], bg_seq=None))
        for i, q in att:
            if "pickup" in q and any(b["prop"] == q["prop"] and j != i and "pickup" not in b for j, b in att): continue
            if "pickup" in q and q["prop"] == "scarf_fly":   # the scarf comes down from the sky into the hand
                hx, hy = hand_xy(tmp.actors[i], q, q["pickup"]); T_ = max(0.3, q["pickup"])
                pts = []
                for k in range(int(T_ * 15) + 1):
                    t = k / 15; u = anim.ease(min(1.0, t / T_), "out")
                    pts.append((t, hx + 420 * (1 - u) + 30 * math.sin(3.1 * t), hy - 560 * (1 - u) + 12 * math.sin(4.3 * t)))
                spec["actors"].append(scarf_path(results[i]["actor"]["z"] + 5, Ss[i], pts, 0, q["pickup"])); continue
            frm = None
            for j, b in att:
                if j != i and b["prop"] == q["prop"] and "pickup" not in b and q["t0"] > 0 and abs(b["t1"] - q["t0"]) < 1e-3:
                    frm = hand_xy(tmp.actors[j], b, b["t1"] - 1e-3)
            if frm is None and q["t0"] > 0 and any(b is not q and b["prop"] == q["prop"] and "pickup" in b for j, b in att if j == i):
                pa = prop_actor(tmp, i, next(b for j, b in att if j == i and b["prop"] == q["prop"] and "pickup" in b), Ss[i], 0, dur, floor)
                frm = (pa["keys"][0]["x"], pa["keys"][0]["y"])
            pa = prop_actor(tmp, i, q, Ss[i], results[i]["actor"]["z"], dur, floor, frm)
            if wind and pa["prop"].startswith("scarf"): flutter(pa, dur)
            spec["actors"].append(pa)
        for i, st in []:   # day09: no chair sprite (floor / sofa / bench in the plate)
            if plate == "rock": continue   # they sit on the rock itself (floor moved to the seat)
            nm = acts[i]["char"]; ratio = (H2F[nm] - 26 - THIGH[nm] - 15) / 163.0
            spec["actors"].append({"image": "media/shots/chair.png", "pivot": [80, 430], "origin": "pivot", "z": results[i]["actor"]["z"] - 5,
                                   "flip": bool(st["flip"]), "keys": [{"t": 0, "x": round(st["x"], 2), "y": floor, "sx": round(Ss[i], 4), "sy": round(Ss[i] * ratio, 4)}]})
        if sid in SCARF_FLY:
            t0, t1, ai = SCARF_FLY[sid]; nx, ny = tmp.actors[ai].point(t0, "head", 0.0); ex, ey = stage[0] - 400, -260.0; pts = []
            for k in range(int((t1 - t0) * 15) + 2):
                t = t0 + k / 15; u = min(1.0, (t - t0) / (t1 - t0)); u = u * u * (1.6 - 0.6 * u)
                pts.append((t, nx + (ex - nx) * u, ny + 30 * Ss[ai] + (ey - ny) * u - 90 * math.sin(math.pi * u)))
            spec["actors"].append(scarf_path(results[ai]["actor"]["z"] + 6, Ss[ai], pts, t0, t1))
        if sid in SCARF_FAR:
            pts = [(k / 15, 1380 + 22 * k / 15, 185 + 14 * math.sin(2.1 * k / 15)) for k in range(int(dur * 15) + 1)]
            spec["actors"].append(scarf_path(2, Ss[0] * 0.45 if Ss else 0.3, pts, 0, 1e9))
    st_ = star_on_pip(spec, results, acts, Ss, dur)
    if st_: spec["actors"].append(st_)
    gst = (GUST.get(sid) or [None, 0.35]) if wind else None
    beats = [(nm_, i, tb) for i, r in enumerate(results) for nm_, tb in r.get("beats", [])]
    hits = sorted(h for r in results for h in r.get("hits", []))
    imp_t = [float(x) for x in re.findall(r"impact\s*عند\s*" + NUM, note)]
    mk_ = re.search(r"طرقات عند\s*([0-9.\sو]+)", note)
    if mk_: imp_t += [float(x) for x in re.findall(NUM, mk_.group(1))]
    imp_t = imp_t or hits[:1] or [round(0.3 * dur, 2)]
    cdef = {"sweat": (0.3 * dur, dur), "tears": (0.25 * dur, dur), "anger_vein": (0.2 * dur, dur), "sparkle": (0.15 * dur, dur),
            "stars": (0.0, dur), "dust": (imp_t[0] if "impact" in fxs or hits else 0.0, dur), "flour_cloud": (imp_t[0], dur),
            "splat": (imp_t[0], dur), "smoke": (0.0, dur), "confetti": (0.3 * dur, dur)}
    for f in fxs:
        if f == "glow": post.append(glow_fx(plate, close, info))
        elif f == "petals": post.append({"type": "petals", "n": 22 if close else 60, "sc": 3.0 if close else 1.0, "seed": 5})
        elif f == "leaves": post.append({"type": "leaves", "n": 7 if not acts else 16, "sc": 2.0 if close else 1.0, "seed": 11, "wind": gst})
        elif f == "fireflies":
            post.append({"type": "fireflies", "n": 14 if close else (70 if sid == "sh26" else 46), "sc": 2.6 if close else 1.0,
                         "t0": FF_T.get(sid, 0.0), "rise": 2.2 if sid == "sh26" else 1.0, "seed": 13})
        elif f == "waves":
            if close or plate == "beach_dolly": print(f"{sid}: waves skipped (no static plate)")
            else: post.append({"type": "waves", "y": info["water"], "seed": 17})
        elif f == "sunglare":
            if close: post.append({"type": "sunglare", "sun": [0.84, 0.14], "screen": True, "strength": 0.5, "fade": GLARE_FADE.get(sid)})
            else: post.append({"type": "sunglare", "sun": info["sun"], "screen": False, "strength": 0.6, "fade": GLARE_FADE.get(sid)})
        elif f == "wind": post.append({"type": "wind", "g": gst, "n": 16, "seed": 19})
        elif f in ("fade_in", "fade_out"): post.append({"type": f, "dur": FADE.get(sid, 1.2 if f == "fade_in" else 2.2)})
        elif f == "flash": post.append({"type": "flash", "t": 0.0})
        elif f == "shake": spec["fx"].append({"type": "shake", "t": 0.2, "dur": 0.6, "amp": 12})
        elif f == "smear":
            for nm_, i_, tb in beats[:3]: spec["fx"].append({"type": "smear", "actor": i_, "t": tb})
        elif f == "speedlines":
            sl = [(nm_, tb) for nm_, i_, tb in beats if nm_ in ("run", "jump", "slip", "fall", "recoil")]
            for nm_, tb in sl[:3]: spec["fx"].append({"type": "speedlines", "t": tb, "dur": 2.0 if nm_ == "run" else 0.5, "dir": "h", "n": 30})
            if not sl: spec["fx"].append({"type": "speedlines", "t": fx_time(note, "speedlines", round(0.25 * dur, 2), dur)[0], "dur": 0.8, "dir": "radial", "n": 40})
        elif f == "impact":
            for ti in imp_t: spec["fx"] += [{"type": "impact", "t": ti}, {"type": "shake", "t": ti, "dur": 0.3, "amp": 10}]
        elif f in COMIC_POST:
            t0_, t1_ = fx_time(note, f, *cdef[f])
            post.append({"type": f, "t0": round(t0_, 3), "t1": round(min(t1_, dur), 3), "seed": 23 + len(post), "close": close})
            if f == "flour_cloud": post.append({"type": "flash", "t": t0_})
        elif f in FX10: post.extend(fx10(f, dict(locals())))
        else: print(f"{sid}: unknown fx {f}")
    for a in spec["actors"]:
        if a.get("prop") == "lantern":
            off = (PROPS["lantern"]["size"][1] * 0.5 - PROPS["lantern"]["grip"][1])
            post.append({"type": "lamp", "t0": a["t0"], "strength": 0.32, "track": [[k["t"], k["x"], k["y"] + off * k["sx"]] for k in a["keys"]]})
    if (row.get("text") or "").strip():
        t0, t1 = text_time(note, dur)
        post.append(title_fx(sid, row["text"].strip(), t0, t1, spec))
    post.sort(key=lambda f: ORDER.get(f["type"], 5))
    return spec


def text_img(txt, px, sw):
    lay = anim.text_layer(txt, px, "#FFF6E8", "#3A2414", sw)
    if isinstance(lay, tuple): lay = lay[0]
    if isinstance(lay, np.ndarray): lay = Image.fromarray(lay)
    return lay.convert("RGBA")


class Shot7(anim.Shot):
    def __init__(s, spec):
        super().__init__(spec, DAY, CH, MED / "plates")
        s.seq = (spec.get("bg_seq") or {}).get("frames"); s.sw = spec.get("bg_switch") or []
        s._cur = spec.get("bg_image"); s.post = [dict(f) for f in spec.get("post_fx", [])]; s._pbase = None
        for f in s.post: s._prep(f)

    def _prep(s, f):
        ty, rng, k = f["type"], np.random.default_rng(f.get("seed", 7)), s.k
        if ty == "glow":
            yy, xx = np.mgrid[0:s.H, 0:s.W].astype(np.float32)
            r = np.hypot(xx - f["c"][0] * s.W, yy - f["c"][1] * s.H) / (f["rad"] * s.W)
            f["_m"] = (np.clip(1 - r, 0, 1) ** 2).astype(np.float32); f["_c"] = np.array(f["col"], np.float32) / 255
        elif ty in ("sunglare", "lamp"):
            f["_yy"], f["_xx"] = np.mgrid[0:s.H // 4, 0:s.W // 4].astype(np.float32)
        elif ty == "petals":
            n = f["n"]; f.update(_x=rng.uniform(0, s.W + 120, n), _y=rng.uniform(0, s.H + 120, n), _v=rng.uniform(50, 120, n) * f["sc"] ** 0.5,
                                 _p=rng.uniform(0, 6.28, n), _s=rng.uniform(5, 10, n),
                                 _c=[(255, int(rng.uniform(170, 205)), int(rng.uniform(190, 215)), 230) for _ in range(n)])
        elif ty == "leaves":
            n, sc = f["n"], f["sc"] * k
            pal = [(118, 150, 62), (150, 172, 70), (200, 142, 58), (176, 98, 48), (96, 130, 58)]
            f.update(_x=rng.uniform(0, s.W + 200 * k, n), _y=rng.uniform(0, s.H + 160 * k, n), _v=rng.uniform(35, 75, n) * sc,
                     _p=rng.uniform(0, 6.28, n), _s=rng.uniform(8, 13, n) * sc, _w=rng.uniform(0.8, 2.2, n) * rng.choice([-1, 1], n),
                     _c=[pal[int(rng.integers(len(pal)))] + (235,) for _ in range(n)])
            ts = np.arange(0, s.dur + 0.1, 1 / 30); f["_G"] = (ts, np.cumsum([wind_str(f.get("wind"), t) for t in ts]) / 30)
        elif ty == "fireflies":
            n = f["n"]; f.update(_x=rng.uniform(0, s.W, n), _y=rng.uniform(0.3 * s.H, 1.04 * s.H, n), _v=rng.uniform(10, 30, n) * k * f["rise"],
                                 _per=rng.uniform(1.1, 2.6, n), _p=rng.uniform(0, 6.28, n), _wob=rng.uniform(10, 26, n) * k)
        elif ty == "waves":
            n = 28; f.update(_x=rng.uniform(0, 1960, n), _v=rng.uniform(8, 22, n) * rng.choice([-1, 1], n), _dy=rng.uniform(-2, 22, n), _r=rng.uniform(2, 5, n))
            if s._cur and not s.seq:
                p = DAY / s._cur; q = _hi_path(p) if HIRES["on"] else None
                s._pbase = Image.open(q or p).convert("RGBA"); s._pk = s._pbase.width / 1920.0
                a = np.asarray(s._pbase.resize((120, 68)), np.float32); wy = f["y"] / 1080 * 68
                ok = np.ones(120, bool)
                for dy in (-1.0, 1.5):
                    row = a[int(min(67, max(0, wy + dy)))]; med = np.median(row, 0); ok &= np.abs(row - med).sum(1) < 75
                f["_ok"] = ok   # columns where the shore is visible (not behind the rock)
        elif ty == "wind":
            n = f["n"]; f.update(_y=rng.uniform(0.08 * s.H, 0.92 * s.H, n), _P=rng.uniform(0.6, 1.2, n), _ph=rng.uniform(0, 1, n),
                                 _L=rng.uniform(160, 380, n) * k, _a=rng.uniform(0.5, 1.0, n))
        elif ty == "text":
            f["_im"] = text_img(f["text"], round(f["size"] * k), max(2, round(7 * k)))

    def _waves_bg(s, t):
        f = next(q for q in s.post if q["type"] == "waves"); kk = s._pk
        im = s._pbase.copy(); d = ImageDraw.Draw(im); wy = f["y"]; ok = f["_ok"]
        for b in range(3):
            ph = t * (0.8 + 0.35 * b) + 2.1 * b; adv = 9 * math.sin(2 * math.pi * (t / 4.5 + 0.31 * b)); yb = wy + 7 + 11 * b + adv
            seg = []
            for xw in range(-16, 1937, 16):
                if not ok[min(119, max(0, xw // 16))]:
                    if len(seg) > 1: d.line(seg, fill=(255, 248, 236, int(165 - 40 * b)), width=max(2, round((3 - 0.6 * b) * kk)))
                    seg = []; continue
                seg.append((xw * kk, (yb + 3.0 * math.sin(xw / 61 - 3 * ph) + 1.6 * math.sin(xw / 19 + 4 * ph)) * kk))
            if len(seg) > 1: d.line(seg, fill=(255, 248, 236, int(165 - 40 * b)), width=max(2, round((3 - 0.6 * b) * kk)))
        for j in range(len(f["_x"])):
            x = (f["_x"][j] + f["_v"][j] * t) % 1960 - 20
            if not ok[min(119, max(0, int(x) // 16))]: continue
            y = wy + 6 + f["_dy"][j] + 4 * math.sin(1.3 * t + j); r = f["_r"][j]
            d.ellipse([(x - 2 * r) * kk, (y - 0.6 * r) * kk, (x + 2 * r) * kk, (y + 0.6 * r) * kk], fill=(255, 250, 240, 150))
        sp = object.__new__(anim.Sprite); sp.size = (1920, 1080); sp.full = im.convert("RGBa"); sp.small, sp.ks, sp.k = sp.full, 1.0, s.k
        sp.alpha = None; sp.wsc = (1 / kk, 1 / kk) if abs(kk - 1) > 1e-6 else None
        s.layers[0] = (sp, 1.0)

    def _bg(s, rel):
        if rel != s._cur: s.layers[0] = (anim.Sprite(DAY / rel, s.k), 1.0); s._cur = rel

    def _scr(s, t):
        cx, cy, z = s.camera(t)
        Rs = anim.T(s.W / 2, s.H / 2) @ anim.R(s._crot) @ anim.T(-s.W / 2, -s.H / 2)
        return Rs @ anim.T(s.W / 2, s.H / 2) @ anim.S(z * s.k) @ anim.T(-cx, -cy), z

    def _up(s, m):
        return np.asarray(Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).resize((s.W, s.H), Image.BILINEAR), np.float32) / 255

    def frame(s, t):
        if s.seq: s._bg(s.seq[min(len(s.seq) - 1, int(t * FPS + 1e-6))])
        elif s.sw: s._bg([p for tt, p in s.sw if tt <= t + 1e-9][-1])
        elif s._pbase is not None: s._waves_bg(t)
        return s._post(super().frame(t).convert("RGB"), t)

    # ---- day09 comic overlays (anchored to actor 0's head / feet; image closeups: face centre) ----
    def _anc(s, t, P):
        chs = [a for a in s.actors if a.char is not None and a.t0 - 1e-9 <= t < a.t1]
        if not chs: return s.W * 0.5, s.H * 0.42, 0.26 * s.H, s.W * 0.5, s.H * 0.95
        a = chs[0]; ch = a.cur(t)[0]; Sc = a.val("scale", t, 1.0); p1 = a.point(t, "head", 0.5)
        hx, hy = P(*p1); qx, qy = P(p1[0], p1[1] + 55 * Sc); fx_, fy_ = P(a.val("x", t), a.val("y", t, 650.0) + ch.hip_to_feet * Sc)
        return hx, hy, max(12.0, math.hypot(qx - hx, qy - hy)), fx_, fy_

    def _comic(s, d, t, P):
        used = False
        for f in s.post:
            if f["type"] not in COMIC_POST or t < f["t0"]: continue
            fd = 1.0 if t <= f["t1"] else 1 - (t - f["t1"]) / 0.4
            if fd <= 0: continue
            hx, hy, r, fx_, fy_ = s._anc(t, P)
            getattr(s, "_c_" + f["type"])(d, f, t - f["t0"], hx, hy, r, fx_, fy_, fd, np.random.default_rng(f["seed"])); used = True
        return used

    def _c_sweat(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        u = anim.ease(min(1.0, a / max(0.5, f["t1"] - f["t0"])), "in"); x, y, q = hx + 0.8 * r, hy - 0.45 * r + 1.1 * r * u, 0.2 * r
        al = int(235 * fd * min(1.0, a / 0.2))
        d.polygon([(x, y - 2.0 * q), (x - 0.9 * q, y - 0.1 * q), (x + 0.9 * q, y - 0.1 * q)], fill=(175, 225, 255, al))
        d.ellipse([x - q, y - q, x + q, y + q], fill=(175, 225, 255, al), outline=(50, 110, 190, al), width=max(2, int(q * 0.12)))
        d.ellipse([x - 0.45 * q, y - 0.55 * q, x - 0.1 * q, y - 0.1 * q], fill=(255, 255, 255, al))

    def _c_tears(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        al = int(210 * fd * min(1.0, a / 0.25)); g = min(1.0, a / 0.4); w = 0.09 * r
        for sg in (-1, 1):
            ex, ey = hx + sg * 0.36 * r, hy + 0.05 * r; L = r * (0.5 + 0.9 * g) * (1 + 0.08 * math.sin(2 * math.pi * a / 0.3 + sg))
            d.polygon([(ex - w, ey), (ex + w, ey), (ex + sg * 0.25 * r + 1.6 * w, ey + L), (ex + sg * 0.25 * r - 1.6 * w, ey + L)], fill=(120, 195, 255, al))
            for j in range(3):
                ph = (a / 0.5 + j / 3) % 1.0; x, y = ex + sg * (0.25 * r + 0.5 * r * ph), ey + L + 1.2 * r * ph * ph
                d.ellipse([x - w, y - w, x + w, y + w], fill=(120, 195, 255, int(al * (1 - ph))))

    def _c_anger_vein(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        cx, cy = hx + 0.62 * r, hy - 0.72 * r; q = 0.3 * r * (1 + 0.18 * abs(math.sin(2 * math.pi * a / 0.32))); wd = max(3, int(0.16 * q))
        for sx in (-1, 1):
            for sy in (-1, 1):
                ox, oy = cx + sx * 0.25 * q, cy + sy * 0.25 * q
                d.line([(ox + sx * 0.9 * q, oy), (ox + sx * 0.25 * q, oy), (ox, oy + sy * 0.25 * q), (ox, oy + sy * 0.9 * q)], fill=(225, 35, 45, int(255 * fd)), width=wd, joint="curve")

    def _c_sparkle(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        for j in range(7):
            if f["close"]: x, y = rng.uniform(0.1, 0.9) * s.W, rng.uniform(0.08, 0.7) * s.H
            else: an, rr = rng.uniform(0, 2 * math.pi), rng.uniform(1.2, 2.4) * r; x, y = hx + rr * math.cos(an), hy + 0.6 * rr * math.sin(an) - 0.3 * r
            tw = max(0.0, math.sin(2 * math.pi * (a / 0.9 + rng.uniform(0, 1)))); q = (0.05 * s.H if f["close"] else 0.18 * r) * (0.4 + 0.6 * tw)
            if tw * fd > 0.03: d.polygon(_star4(x, y, q), fill=(255, 250, 215, int(240 * tw * fd)))

    def _c_stars(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        for j in range(3):
            th = 2 * math.pi * (a / 0.9 + j / 3); x, y, q = hx + 1.05 * r * math.cos(th), hy - 1.05 * r + 0.28 * r * math.sin(th), 0.22 * r
            pts = [(x + q * (1 if i % 2 == 0 else 0.45) * math.sin(math.pi * i / 5), y - q * (1 if i % 2 == 0 else 0.45) * math.cos(math.pi * i / 5)) for i in range(10)]
            d.polygon(pts, fill=(255, 222, 70, int(255 * fd)), outline=(140, 90, 0, int(255 * fd)))

    def _c_dust(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        if f["close"]:
            for j in range(40):
                x0, y0, v, sz = rng.uniform(0, s.W), rng.uniform(0, s.H), rng.uniform(15, 50), rng.uniform(3, 9)
                y, x = (y0 + v * a) % s.H, x0 + 12 * math.sin(a * 1.3 + j)
                d.ellipse([x - sz, y - sz, x + sz, y + sz], fill=(250, 248, 240, int(170 * fd)))
            return
        g = min(1.0, a / 1.6)
        for j in range(10):
            sg, sp = (-1 if j % 2 else 1), rng.uniform(0.5, 1.4)
            x, y = fx_ + sg * r * (0.4 + 1.8 * sp * anim.ease(g, "out")), fy_ - 0.2 * r - 0.5 * r * sp * g; rad = r * (0.25 + 0.6 * g) * sp
            if g < 1: d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(235, 228, 215, int(170 * (1 - g) * fd)))

    def _c_flour_cloud(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        g = anim.ease(min(1.0, a / 0.6), "out"); al = int(245 * fd * (1 - _cl((a - 0.9) / 2.2)))
        for j in range(16):
            an, di, sz = rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 1.0), rng.uniform(0.5, 1.1)
            x, y = hx + math.cos(an) * di * 2.6 * r * g, hy + math.sin(an) * di * 1.8 * r * g + 0.3 * r * a; rad = r * sz * (0.4 + 1.3 * g)
            if al > 4: d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(252, 250, 244, al))

    def _c_splat(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        pop = anim.ease(min(1.0, a / 0.12), "out"); col, ol = (238, 212, 158, int(240 * fd)), (150, 105, 55, int(240 * fd))
        for j in range(9):
            if f["close"]: x, y = hx + rng.uniform(-1.3, 1.3) * r, hy + rng.uniform(-1.0, 1.1) * r
            else: x, y = rng.uniform(0.08, 0.92) * s.W, rng.uniform(0.06, 0.45) * s.H
            sz = rng.uniform(0.25, 0.6) * (r if f["close"] else 0.11 * s.H) * pop; dr = rng.uniform(0.5, 2.0) * sz * min(1.0, a / 2.5)
            d.rectangle([x - 0.18 * sz, y, x + 0.18 * sz, y + sz + dr], fill=col)
            d.ellipse([x - 0.2 * sz, y + 0.8 * sz + dr, x + 0.2 * sz, y + 1.2 * sz + dr], fill=col)
            d.ellipse([x - sz, y - 0.8 * sz, x + sz, y + 0.8 * sz], fill=col, outline=ol, width=3)
            for m_ in range(4):
                an, dd = rng.uniform(0, 2 * math.pi), rng.uniform(1.2, 1.8) * sz; q = 0.15 * sz
                d.ellipse([x + dd * math.cos(an) - q, y + dd * math.sin(an) - q, x + dd * math.cos(an) + q, y + dd * math.sin(an) + q], fill=col)

    def _c_smoke(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        for j in range(18):
            ph, ox = (a / 2.4 + j / 18) % 1.0, rng.uniform(-0.8, 0.8)
            if a < ph * 2.4: continue
            x, y = hx + ox * r + 0.4 * r * math.sin(2 * math.pi * (ph + j * 0.13)), hy - 0.2 * r - 3.0 * r * ph; rad = r * (0.35 + 1.1 * ph)
            d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=(62, 60, 64, int(150 * fd * math.sin(math.pi * ph))))

    def _c_confetti(s, d, f, a, hx, hy, r, fx_, fy_, fd, rng):
        cols = [(255, 90, 110), (255, 205, 60), (90, 200, 255), (130, 230, 120), (220, 130, 255)]
        for j in range(90):
            x0, v, sp, ph, c, off = rng.uniform(0, s.W), rng.uniform(160, 320), rng.uniform(2, 6), rng.uniform(0, 1), int(rng.integers(0, 5)), rng.uniform(0, 300)
            y = -40 + v * a - off; x = x0 + 30 * math.sin(sp * a + ph * 6); an = sp * a + ph * 6
            if -20 < y < s.H + 20:
                ca, sa = math.cos(an) * 9, math.sin(an) * 9
                d.polygon([(x - ca + 0.5 * sa, y - sa - 0.5 * ca), (x + ca + 0.5 * sa, y + sa - 0.5 * ca), (x + ca - 0.5 * sa, y + sa + 0.5 * ca), (x - ca - 0.5 * sa, y - sa + 0.5 * ca)], fill=cols[c] + (int(255 * fd),))

    def _post(s, im, t):
        if not s.post: return im
        scr, z = s._scr(t); k = s.k
        def P(x, y):
            q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
        arr = None
        for f in s.post:
            ty = f["type"]
            if ty not in ("grade", "shadow", "glow", "sunglare", "lamp"): continue
            if arr is None: arr = np.asarray(im, dtype=np.float32).copy()
            if ty == "glow":
                a = f["strength"] * anim.ease(min(1.0, t / 0.8 + 0.3)) * (1 + 0.08 * math.sin(2 * math.pi * t / 3.1))
                g = f["_m"][..., None] * (a * f["_c"]); arr[:] = 255 - (255 - arr) * (1 - g)
            elif ty == "sunglare":
                fa = 1.0 if not f.get("fade") else 1 - _cl((t - f["fade"][0]) / (f["fade"][1] - f["fade"][0]))
                if fa <= 0.01: continue
                sx, sy = (f["sun"][0] * s.W, f["sun"][1] * s.H) if f["screen"] else P(*f["sun"])
                xx, yy = f["_xx"], f["_yy"]; gx, gy, gw = sx / 4, sy / 4, s.W / 4
                a = f["strength"] * fa * (1 + 0.05 * math.sin(2 * math.pi * t / 2.7)); dd = np.hypot(xx - gx, yy - gy)
                m = np.clip(1 - dd / (0.42 * gw), 0, 1) ** 2.4 * a + np.clip(1 - dd / (0.06 * gw), 0, 1) ** 0.8 * a * 0.6
                m += np.exp(-((yy - gy) / (0.006 * gw)) ** 2) * np.clip(1 - np.abs(xx - gx) / (0.5 * gw), 0, 1) ** 2 * a * 0.35
                cxg, cyg = gw / 2, s.H / 8
                for u, rad, al in ((0.55, 0.035, 0.22), (1.2, 0.022, 0.28), (1.55, 0.06, 0.14), (2.0, 0.03, 0.2)):
                    hx, hy = gx + (cxg - gx) * u, gy + (cyg - gy) * u
                    m += np.clip(1 - np.hypot(xx - hx, yy - hy) / (rad * gw), 0, 1) ** 0.6 * al * a
                M = s._up(m); arr[:] = 255 - (255 - arr) * (1 - M[..., None] * np.array([1.0, 0.80, 0.55], np.float32))
            elif ty == "lamp":
                if t < f["t0"]: continue
                tr = f["track"]; ts_ = [q[0] for q in tr]
                sx, sy = P(float(np.interp(t, ts_, [q[1] for q in tr])), float(np.interp(t, ts_, [q[2] for q in tr])))
                a = f["strength"] * (1 + 0.08 * math.sin(2 * math.pi * 1.9 * t) + 0.04 * math.sin(2 * math.pi * 5.3 * t))
                m = np.clip(1 - np.hypot(f["_xx"] - sx / 4, f["_yy"] - sy / 4) / (0.17 * s.W / 4 * z), 0, 1) ** 2 * a
                M = s._up(m); arr[:] = 255 - (255 - arr) * (1 - M[..., None] * np.array([1.0, 0.70, 0.36], np.float32))
        if arr is not None: im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        ov = Image.new("RGBA", (s.W, s.H), (0, 0, 0, 0)); used = False; d = ImageDraw.Draw(ov)
        for f in s.post:
            ty = f["type"]
            if ty == "petals":
                sc = f["sc"]
                for j in range(len(f["_x"])):
                    y = (f["_y"][j] + f["_v"][j] * t) % (s.H + 120) - 60
                    x = (f["_x"][j] - 40 * sc * t + 45 * sc * math.sin(1.3 * t + f["_p"][j])) % (s.W + 120) - 60
                    ww = f["_s"][j] * sc * (0.25 + 0.75 * abs(math.cos(2.3 * t + f["_p"][j]))); hh = f["_s"][j] * sc * 0.6
                    d.ellipse([x - ww, y - hh, x + ww, y + hh], fill=f["_c"][j])
                used = True
            elif ty == "leaves":
                ts, G = f["_G"]; gi = float(np.interp(t, ts, G)); sc = f["sc"] * k
                for j in range(len(f["_x"])):
                    y = (f["_y"][j] + f["_v"][j] * t) % (s.H + 160 * k) - 80 * k
                    x = (f["_x"][j] - (28 * t + 520 * gi) * sc + 46 * sc * math.sin(0.9 * t + f["_p"][j])) % (s.W + 200 * k) - 100 * k
                    th = f["_p"][j] + f["_w"][j] * t; L = f["_s"][j]; wd = L * (0.12 + 0.38 * abs(math.cos(1.6 * t + f["_p"][j])))
                    c, sn = math.cos(th), math.sin(th)
                    d.polygon([(x + c * u - sn * v, y + sn * u + c * v) for u, v in ((L, 0), (0.2 * L, wd), (-L, 0), (0.2 * L, -wd))], fill=f["_c"][j])
                used = True
            elif ty == "fireflies":
                ramp = _cl((t - f["t0"]) / 1.5)
                if ramp <= 0: continue
                hl = Image.new("L", (s.W // 4, s.H // 4), 0); dh = ImageDraw.Draw(hl); sc = f["sc"] * k; tt = max(0.0, t - f["t0"]); cores = []
                for j in range(len(f["_x"])):
                    y = (f["_y"][j] - f["_v"][j] * tt) % (1.08 * s.H) - 0.04 * s.H
                    x = f["_x"][j] + f["_wob"][j] * math.sin(0.7 * t + f["_p"][j])
                    b = max(0.0, math.sin(2 * math.pi * t / f["_per"][j] + f["_p"][j])) ** 1.4 * ramp
                    if b < 0.03: continue
                    r = 9 * sc * (0.6 + 0.4 * b); dh.ellipse([(x - r) / 4, (y - r) / 4, (x + r) / 4, (y + r) / 4], fill=int(200 * b)); cores.append((x, y, b))
                gl = Image.new("RGBA", (s.W, s.H), (255, 226, 120, 0))
                gl.putalpha(hl.filter(ImageFilter.GaussianBlur(2.2)).resize((s.W, s.H), Image.BILINEAR)); ov.alpha_composite(gl)
                for x, y, b in cores:
                    r = 2.6 * sc; d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 252, 210, int(255 * b)))
                used = True
            elif ty == "wind":
                st = wind_str(f["g"], t)
                if st <= 0.12: continue
                for j in range(len(f["_y"])):
                    c = (t / f["_P"][j] + f["_ph"][j]) % 1.0; hx = s.W * (1.2 - 1.45 * c); L = f["_L"][j] * (0.6 + 0.4 * min(st, 1.4))
                    al = int(min(1.0, st) * 80 * f["_a"][j] * math.sin(math.pi * c))
                    if al < 6: continue
                    d.line([(hx + L * u, f["_y"][j] + 14 * k * math.sin(2 * math.pi * (0.9 * u + 0.8 * t + 0.3 * j))) for u in np.linspace(0, 1, 9)],
                           fill=(255, 255, 255, al), width=max(1, round(2 * k)))
                used = True
            elif ty == "text":
                a = min(_cl((t - f["t0"]) / 0.6), _cl((f["t1"] - t) / 0.6))
                if a > 0:
                    lay = f["_im"]; L2 = lay.copy(); L2.putalpha(lay.getchannel("A").point(lambda v: int(v * a)))
                    ov.alpha_composite(L2, (int(s.W / 2 - lay.width / 2), int(f["y"] * k - lay.height / 2))); used = True
            elif ty == "flash":
                a = 1 - (t - f.get("t", 0)) / 0.25
                if 0 < a <= 1: ov.alpha_composite(Image.new("RGBA", (s.W, s.H), (255, 255, 255, int(220 * a)))); used = True
        used = s._comic(d, t, P) or used
        if used: im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
        fade = 1.0
        for f in s.post:
            if f["type"] == "fade_in": fade *= anim.ease(min(1.0, t / f["dur"]))
            if f["type"] == "fade_out": fade *= anim.ease(_cl((s.dur - t) / f["dur"]))
        if fade < 0.999: im = ImageEnhance.Brightness(im).enhance(fade)
        return im


def job(a):
    sid, mode, scale, out, maxdur = a
    try:
        HIRES["on"] = scale >= 2
        t0 = time.time(); spec = build(ROWS[sid], scale)
        if mode == "dry": return sid, time.time() - t0, 0, 0.0
        (HERE / f"{sid}{'_4k' if scale >= 2 else ''}.json").write_text(json.dumps(spec, ensure_ascii=False, separators=(",", ":")))
        shot = Shot7(spec); dur = spec["duration"]
        if mode == "check":
            ims = [shot.frame(tt).resize((256, 144), Image.LANCZOS) for tt in (min(0.3, dur / 4), dur / 2, max(0.0, dur - 0.3))]
            st = Image.new("RGB", (768, 144)); [st.paste(im, (256 * j, 0)) for j, im in enumerate(ims)]
            st.save(DAY / "build/_check" / f"{sid}.png"); return sid, time.time() - t0, 3, 0.0
        n = round(dur * FPS)
        if maxdur: n = min(n, round(maxdur * FPS))
        Wo, Ho = spec["size"]; outp = Path(out) if out else HERE / f"{sid}.mp4"
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{Wo}x{Ho}", "-r", str(FPS),
                               "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "18" if scale >= 2 else "19", "-pix_fmt", "yuv420p",
                               "-movflags", "+faststart", str(outp)], stdin=subprocess.PIPE)
        t1 = time.time()
        try:
            for i in range(n): ff.stdin.write(shot.frame(i / FPS).tobytes())
        finally: ff.stdin.close()
        if ff.wait(): raise RuntimeError("ffmpeg failed")
        return sid, time.time() - t0, n, time.time() - t1
    except Exception:
        return sid, "ERR " + traceback.format_exc()[-1800:], 0, 0.0


def check_sheet(ids):
    tw, th, gap, per = 768, 144, 12, 2
    strips = [(i, DAY / "build/_check" / f"{i}.png") for i in ids]; strips = [(i, p) for i, p in strips if p.exists()]
    rows = math.ceil(len(strips) / per); S_ = Image.new("RGB", (per * tw + gap, rows * (th + 4)), (25, 25, 25)); d = ImageDraw.Draw(S_)
    for j, (i, p) in enumerate(strips):
        x, y = (j % per) * (tw + gap), (j // per) * (th + 4); S_.paste(Image.open(p), (x, y))
        d.rectangle([x, y, x + 44, y + 14], fill=(0, 0, 0)); d.text((x + 3, y + 2), i, fill=(255, 255, 0))
    out = DAY / "build/check_strips.png"; S_.save(out); print("check sheet", out)


def sheet_from_video(ids, out):
    items = []
    for sid in ids:
        mid = float(ROWS[sid]["dur"]) / 2
        png = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{mid:.3f}", "-i", str(HERE / f"{sid}.mp4"), "-frames:v", "1",
                              "-vf", "scale=320:180", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if png: items.append((sid, Image.open(io.BytesIO(png))))
    cols = 8; rows = math.ceil(len(items) / cols); S_ = Image.new("RGB", (cols * 320, rows * 180)); d = ImageDraw.Draw(S_)
    for j, (sid, im) in enumerate(items):
        S_.paste(im, ((j % cols) * 320, (j // cols) * 180)); d.text(((j % cols) * 320 + 3, (j // cols) * 180 + 2), sid, fill=(255, 255, 0))
    S_.save(out); print("sheet", out)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--dry", action="store_true"); ap.add_argument("--check", action="store_true"); ap.add_argument("--sheet")
    ap.add_argument("--scale", type=int, default=1); ap.add_argument("--max-dur", type=float, default=0.0); ap.add_argument("--out")
    a = ap.parse_args()
    check_framing(); check_layers()
    ids = a.only.split(",") if a.only else list(ROWS)
    if a.sheet: return sheet_from_video(ids, a.sheet)
    if any(ROWS[i]["plate"] == "beach_dolly" for i in ids): ensure_dolly()
    make_blinks(); make_chair()
    mode = "dry" if a.dry else "check" if a.check else "video"
    outs = a.out.split(",") if a.out else [None] * len(ids)
    if a.check: (DAY / "build/_check").mkdir(parents=True, exist_ok=True)
    tasks = sorted(zip(ids, outs), key=lambda p: -float(ROWS[p[0]]["dur"]))
    T0, errs, timing = time.time(), 0, {}
    with Pool(max(1, min(a.jobs, len(ids)))) as pool:
        for sid, r, n, rs in pool.imap_unordered(job, [(i, mode, a.scale, o, a.max_dur) for i, o in tasks]):
            if isinstance(r, str): print(sid, r, flush=True); errs += 1; continue
            print(f"{sid} {r:.1f}s" + (f" {n} fr {1000 * rs / n:.0f} ms/fr" if n and rs else ""), flush=True)
            if mode == "video" and n: timing[sid] = {"frames": n, "render_s": round(rs, 2), "ms_per_frame": round(1000 * rs / n, 1)}
    print(f"total {time.time() - T0:.1f}s errors {errs}")
    if timing:
        p = MED / "render_timing_shots.json"; J = json.loads(p.read_text()) if p.exists() else {}
        key = "4k_3840x2160" if a.scale >= 2 else "1080p_1920x1080"; J.setdefault(key, {"shots": {}})["shots"].update(timing)
        sh = J[key]["shots"]; J[key]["avg_ms_per_frame_per_core"] = round(sum(v["render_s"] for v in sh.values()) * 1000 / sum(v["frames"] for v in sh.values()), 1)
        J[key]["parallel_jobs"] = min(a.jobs, len(ids)); J[key]["cpu"] = os.cpu_count()
        p.write_text(json.dumps(J, indent=1)); print("timing ->", p)
    if a.check: check_sheet(ids)


# ======================= day10: Pip, suits, seats, layer check, titles, sci-fi fx =======================
anim.HOLD_POSE.update({"tablet": (20, 95, "fist", 0.0), "wrench": (15, 85, "fist", 0.0), "mug": (15, 100, "fist", 0.0),
                       "battery_cell": (20, 95, "fist", 0.0), "glow_rock": (25, 95, "open", 0.0), "toolbox": (5, 5, "fist", 0.0),
                       "star_sticker": (30, 80, "open", 0.0), "panel_piece": (20, 90, "fist", 0.0)})
FX10 = ("stars_twinkle", "meteor", "alarm_flash", "sparks", "dust_lowg", "glitch", "power_up", "hologram")
CUES = [(float(r["t"]), r["sfx"]) for r in csv.DictReader(open(DAY / "audio/sfx_cues.csv"))] if (DAY / "audio/sfx_cues.csv").exists() else []
SHOT_T0, _acc = {}, 0.0
for _i in IDS: SHOT_T0[_i] = _acc; _acc += float(ROWS[_i]["dur"])


def cue_times(sid, *keys):
    t0, d = SHOT_T0[sid], float(ROWS[sid]["dur"])
    return [round(t - t0, 3) for t, n in CUES if t0 - 1e-6 <= t < t0 + d and any(k in n for k in keys)]


def check_layers():
    """day10 mandate 1-2: sit only where layout has seats; every carried/held prop has rot[verb]; parts per view"""
    errs = []
    for r in ROWS.values():
        acts_ = [x for x in (r["actors"] or "").split("|") if x.strip()]; A = (r["action"] or "").split("|")
        for i in range(len(acts_)):
            s_ = A[i] if i < len(A) else ""
            if "sit" in [q.split(":")[0] for q in s_.split("+")] and not r["plate"].startswith("closeup:") and not LAYOUT.get(r["plate"], {}).get("seats"):
                errs.append(f"{r['id']}: sit on {r['plate']} (no seats in layout.json)")
            for q in s_.split("+"):
                v, _, pr = q.partition(":")
                if v in ("carry", "hold", "give", "take"):
                    if pr not in PROPS: errs.append(f"{r['id']}: unknown prop {pr}")
                    elif rot_verb(pr, "carry" if v == "carry" else "hold") is None: errs.append(f"{r['id']}: {pr} has no usable rot for {v}")
    for nm in ("hana", "kaito"):
        for v in ("side", "q34", "front", "back"):
            P_ = json.loads((CH / nm / v / "rig.json").read_text())["parts"]
            if v == "back" and "badge" in P_: errs.append(f"{nm}/back draws the front badge")
            for n in ("helmet", "pack", "pack_straps"):
                if n in P_ and P_[n].get("default") != "hidden": errs.append(f"{nm}/{v}/{n} not hidden by default")
            if "pack_straps" in P_ and P_["pack_straps"].get("group") != "pack": errs.append(f"{nm}/{v}/pack_straps not in group pack")
    if "screen" in json.loads((CH / "pip/back/rig.json").read_text())["parts"]: errs.append("pip/back has a screen")
    if errs: sys.exit("LAYER CHECK ERROR: " + "; ".join(errs))
    print("layer check OK (seats, prop rot, parts per view)")


def prop_rot(q, act_s):
    verb = q.get("verb") or ("carry" if f"carry:{q['prop']}" in act_s else "hold"); q["verb"] = verb
    v_ = rot_verb(q["prop"], verb); q["rot"] = PROPS[q["prop"]]["rot"][v_] if v_ else q.get("rot", 0.0)


def rot_verb(prop, verb):
    """props.json rot key for a verb: the verb itself, else hold -> carry -> rest"""
    R_ = PROPS.get(prop, {}).get("rot", {})
    return next((v for v in (verb, "hold", "carry", "rest") if v in R_), None)


def seat_for(plate, act_s, note, x):
    seats = LAYOUT.get(plate, {}).get("seats") or []
    if not seats or not ("sit" in [q.split(":")[0] for q in act_s.split("+")] or re.search(r"جالس|متربع", note[:90])): return None
    m = re.search(r"seats\[(\d+)\]", note)
    s_ = seats[int(m.group(1))] if m and int(m.group(1)) < len(seats) else min(seats, key=lambda q: abs(q["x"] - x))
    return float(s_["x"]), float(s_["y"])


def suit(sid, plate, note, i, actor):
    """helmet + pack outside (surface_*, array*) and in the airlock when the note says so; take-off time from the note"""
    if not (plate.startswith(("surface_", "array")) or (plate == "airlock" and re.search(r"خوذ|بدل", note))): return
    actor["show"] = ["helmet", "pack", "pack_straps"]
    m = re.search(r"يفك\S*\s+(?:ال)?خوذ\S*[^.]*?عند\s*" + NUM + r"\s*ث?\s*(?:و\s*" + NUM + ")?", note)
    if m: actor["keys"].append({"t": float(m.group(2) if i == 1 and m.group(2) else m.group(1)), "hide": ["helmet"]})
    m = re.search(r"(?:يلبس|يرتدي|يضع)\S*\s+(?:ال)?خوذ\S*[^.]*?عند\s*" + NUM, note)
    if m: actor["keys"] += [{"t": 0.0, "hide": ["helmet"]}, {"t": float(m.group(1)), "hide": []}]


def alarm_plate(plate):
    """the alarm glow bakes a wide red bar on the right edge: pull the excess red down with a ramp (cached in build/)"""
    rel = f"media/plates/{plate}.png"
    if not plate.endswith("_alarm"): return rel
    out = DAY / "build/plates_fix" / f"{plate}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True); a = np.asarray(Image.open(MED / "plates" / f"{plate}.png").convert("RGB"), np.float32)
        red = (a[..., 0] - 0.5 * (a[..., 1] + a[..., 2])).mean(0); base = float(np.median(red[: int(0.6 * W)])); x0 = W
        while x0 > 0.55 * W and red[x0 - 1] > base + 18: x0 -= 1
        w = max(60, W - x0 + 120); g = np.clip((np.arange(W) - (W - w)) / w, 0, 1) ** 1.3
        ex = np.clip(a[..., 0] - 0.5 * (a[..., 1] + a[..., 2]) - base, 0, None)
        a[..., 0] -= 0.8 * ex * g[None]; a *= (1 - 0.18 * g)[None, :, None]
        _save_atomic(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)), out); print(f"  {plate}: red edge from x={x0} softened")
    return str(out.relative_to(DAY))


_HOT = {}
def hot_spot(plate):
    if plate in _HOT: return _HOT[plate]
    a = np.asarray(Image.open(MED / "plates" / f"{plate}.png").convert("RGB").resize((480, 270)), np.float32)
    m = ((a[..., 0] > 170) & (a[..., 0] - a[..., 2] > 90) & (a[..., 1] > 80)).astype(np.float32); m[: int(0.15 * 270)] = 0
    if m.sum() < 3: r = [0.6 * W, 0.55 * H]
    else:
        b = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6)), np.float32)
        y, x = np.unravel_index(int(np.argmax(b)), b.shape); r = [float(x * 4 + 2), float(y * 4 + 2)]
    _HOT[plate] = r; return r


def key_xy(actor, t):
    ks = [k for k in actor["keys"] if "x" in k]; ts = [k["t"] for k in ks]
    return float(np.interp(t, ts, [k["x"] for k in ks])), float(np.interp(t, ts, [k["y"] for k in ks]))


def title_fx(sid, txt, t0, t1, spec):
    """mandate 3: titles in the lower third (big only on the empty opening shot), moved if a head would be under them"""
    chars = [a for a in spec["actors"] if "char" in a]; big = sid == IDS[0] and not chars
    d = {"type": "text", "text": txt, "t0": t0, "t1": t1, "y": 430 if big else 905, "size": 150 if big else 96}
    if chars:
        tmp = Shot7(dict(spec, post_fx=[])); lay = text_img(txt, d["size"], 7); w2, h2 = lay.width / 2 + 40, lay.height / 2 + 90
        for y in (905, 990):
            hit = False
            for tt in np.linspace(t0, min(t1, spec["duration"] - 0.01), 7):
                tmp.frame(tt) if not hasattr(tmp, "_crot") else None; scr, _ = tmp._scr(tt)
                for a in tmp.actors:
                    if a.char is None or not (a.t0 <= tt < a.t1) or "head" not in a.cur(tt)[0].parts: continue
                    q = scr @ np.array([*a.point(tt, "head", 0.5), 1.0])
                    hit |= abs(q[0] - 960) < w2 and abs(q[1] - y) < h2
            if not hit: d["y"] = y; break
        else: print(f"WARN {sid}: title over a head")
    return d


def star_on_pip(spec, results, acts, Ss, dur):
    """give:star_sticker -> the sticker stays on Pip's chest from the hand-over on"""
    gv = [(i, w) for i, r in enumerate(results) for w in r["windows"] if w[0] == "give:star_sticker"]
    pj = [j for j, a in enumerate(acts) if a["char"] == "pip"]
    if not gv or not pj: return None
    j = pj[0]; tg = gv[0][1][1] + 0.5 * (gv[0][1][2] - gv[0][1][1]); tmp = Shot7(dict(spec, post_fx=[]))
    ai = next(k for k, a in enumerate(spec["actors"]) if a is results[j]["actor"]); keys = []
    for k in range(int((dur - tg) * 15) + 2):
        t = min(dur, tg + k / 15); q = tmp.actors[ai].world(t)["body"] @ np.array([80.0, 72.0, 1.0])
        keys.append({"t": round(t, 4), "ease": "linear", "x": round(float(q[0]), 2), "y": round(float(q[1]), 2), "rot": 0, "sx": round(Ss[j] * 0.9, 4), "sy": round(Ss[j] * 0.9, 4)})
    return {"image": "media/props/star_sticker.png", "pivot": PROPS["star_sticker"]["grip"], "origin": "pivot", "z": results[j]["actor"]["z"] + 3,
            "t0": tg, "t1": 1e9, "keys": keys}


# ---------------- Pip: own rig, screen faces, rolls / hover / spin / beep / carry / trip ----------------
PIP_GRIP = json.loads((CH / "pip/side/rig.json").read_text())["meta"]["grip_local"]


def pip_act(sid, act_s, dur, a, floor, S, face, note, stage, other, z, idx, views):
    view0 = a["view"] if a["view"] in views else "front"; x = a["x"]; sv = lambda v: v in ("side", "q34")
    toks = [q.strip() for q in act_s.split("+") if q.strip()]
    carry = [q.split(":", 1)[1] for q in toks if q.split(":")[0] in ("carry", "hold")]
    seq = [q for q in toks if q.split(":")[0] not in ("carry", "hold")] or ["hover"]
    anc = {}
    for i, q in enumerate(seq):
        nm = re.escape(q.split(":")[0])
        m = re.search(nm + r"[^.،]{0,30}?" + NUM + r"\s*-\s*" + NUM, note) or re.search(nm + r"[^.،]{0,20}?(?:عند|من)\s*" + NUM, note)
        if m and i > 0: anc[i] = float(m.group(1))
    W_ = anim.act_windows(seq, dur, anc); margin = 130 * S + 60; moves, xc = [], x
    for q, t0, t1 in W_:
        nm, T = q.split(":")[0], t1 - t0
        if nm == "roll_in_l": moves.append((t0, t0 + 0.8 * T, stage[0] - margin, x, "out")); xc = x
        elif nm == "roll_in_r": moves.append((t0, t0 + 0.8 * T, stage[1] + margin, x, "out")); xc = x
        elif nm == "roll_out_l": moves.append((t0, t1, xc, stage[0] - margin, "in")); xc = stage[0] - margin
        elif nm == "roll_out_r": moves.append((t0, t1, xc, stage[1] + margin, "in")); xc = stage[1] + margin
    def xpos(t):
        xv = moves[0][2] if moves else x
        for m0, m1, a0, a1, e in moves:
            if t < m0: return xv
            if t <= m1: return a0 + (a1 - a0) * anim.ease((t - m0) / max(1e-6, m1 - m0), e)
            xv = a1
        return xv
    # facing / view events (spin = quick view cycle; rolling in side views faces the motion)
    fl0 = (other[0] < x) if other else x > 960
    if moves and moves[0][0] < 0.05: fl0 = moves[0][3] < moves[0][2]
    if not sv(view0): fl0 = False
    ev, cv, cf = [(0.0, view0, fl0)], view0, fl0
    for q, t0, t1 in W_:
        nm = q.split(":")[0]
        mv = [m for m in moves if abs(m[0] - t0) < 1e-6]
        if mv and sv(cv) and t0 > 0.05 and ((mv[0][3] < mv[0][2]) != cf): cf = mv[0][3] < mv[0][2]; ev.append((t0, cv, cf))
        if nm == "spin":
            sd = min(0.8, 0.6 * (t1 - t0)); half = "نصف" in note
            cyc = ([("front", False), (cv, not cf), ("back", False), (cv, cf)] if sv(cv) else
                   [("side", False), ("back", False), ("side", True), ("front", False)])
            cyc = [c for c in cyc if c[0] in views][: 2 if half else 4]
            for k, (v, f) in enumerate(cyc): ev.append((round(t0 + sd * (k + 1) / (len(cyc) + 1), 4), v, f))
            if cyc: cv, cf = cyc[-1]
    state = lambda t: [e for e in ev if e[0] <= t + 1e-9][-1]
    beeps = cue_times(sid, "beep") if "beep" in seq else []
    if "beep" in seq and not beeps: beeps = [round(t0 + 0.1, 3) for q, t0, t1 in W_ if q == "beep"]
    blk = re.search(r"سوداء حتى\s*" + NUM, note)
    keys, N = [], max(1, int(round(dur * 15)))
    for k in range(N + 1):
        t = min(dur, k / 15); i = next((j for j, w in enumerate(W_) if t < w[2]), len(W_) - 1); q, t0, t1 = W_[i]
        nm, T, tau = q.split(":")[0], t1 - t0, t - t0; v, f, = state(t)[1:]; fd = -1 if f else 1
        dy = (10 if nm == "hover" else 6) * S * math.sin(2 * math.pi * t / 1.2); rot, head, lift, xo = 0.0, 0.0, 0.0, 0.0
        vel = (xpos(t + 0.03) - xpos(t - 0.03)) / 0.06; rot -= 10 * min(1.0, abs(vel) / (500 * S))
        for m0, m1, a0, a1, e in moves:
            if e == "out" and t > m1: rot += 9 * anim._spr(t - m1, 0.6, 0.25) * max(0.0, 1 - (t - m1) / 1.5)
        lift = 0.1 * min(1.0, abs(vel) / (500 * S))
        if nm == "hover": lift += 0.25 + 0.1 * math.sin(2 * math.pi * t / 1.2 - 0.5)
        elif nm == "spin":
            sd = min(0.8, 0.6 * T); u = tau / sd
            lift += 0.6 * math.sin(math.pi * min(1.0, max(0.0, u - 0.08))) if u < 1.08 else 0.3 * anim._spr(tau - sd, 0.5, 0.2)
        elif nm == "trip":
            a_, b_ = min(0.2, 0.15 * T), min(0.2, 0.15 * T) + min(0.5, 0.3 * T); r1 = b_ + min(0.7, 0.35 * T)
            if tau < a_: rot -= 55 * anim.ease(tau / a_); lift += 0.9 * tau / a_
            elif tau < b_: rot -= 55 - 10 * math.sin(math.pi * (tau - a_) / (b_ - a_)); dy = 18 * S + 4 * S * abs(math.sin(9 * tau)); lift += 0.9
            elif tau < r1: u = anim.ease((tau - b_) / (r1 - b_)); rot -= 55 * (1 - u); dy = 18 * S * (1 - u) + dy * u; lift += 0.9 * (1 - u)
            else: rot += 8 * anim._spr(tau - r1, 0.5, 0.2)
            xo = fd * 30 * S * min(1.0, tau / max(1e-3, b_))
        elif nm == "shock":
            e = math.exp(-tau / 0.25) * math.sin(math.pi * min(1.0, tau / 0.12)); dy -= 26 * S * e; lift += 0.7 * min(1.0, tau / 0.1) * math.exp(-tau / 0.8)
        elif nm == "recoil": xo = -fd * 40 * S * anim.ease(min(1.0, tau / 0.2), "out"); rot += 14 * anim._spr(tau, 0.5, 0.2)
        elif nm == "look_up": head = 18 * anim._rp(tau, 0, 0.4)
        elif nm == "laugh": dy -= 7 * S * abs(math.sin(2 * math.pi * tau / 0.35)); rot += 4 * math.sin(2 * math.pi * tau / 0.35)
        elif nm == "sit": dy += 18 * S * anim._rp(tau, 0, 0.5)
        elif nm == "moon_jump":   # slow low-gravity hop of the whole robot
            air = max(0.9, min(1.4, 0.7 * T)); u = (tau - 0.25) / air
            if tau < 0.25: dy += 10 * S * math.sin(math.pi * tau / 0.25)
            elif u <= 1: dy -= 150 * S * 4 * u * (1 - u); lift += 0.5 * math.sin(math.pi * u); rot += 6 * math.sin(2 * math.pi * u)
            else: dy += 8 * S * max(0.0, anim._spr(tau - 0.25 - air, 0.6, 0.2))
        for tb in beeps:
            if t >= tb: e = math.exp(-(t - tb) / 0.15); dy -= 9 * S * e; lift += 0.4 * e
        up, lo = 12 + 100 * lift, 20 + 10 * lift
        if nm in ("point", "give", "take"): up = 95 * anim._rp(tau, 0, 0.3) + up * (1 - anim._rp(tau, 0, 0.3)); lo = 5
        if nm == "wave": up, lo = 150, 20 + 25 * math.sin(2 * math.pi * tau / 0.5)
        pose = {"head": head, "arm_upper_f": up, "arm_lower_f": lo, "arm_upper_b": 8 + 80 * lift, "arm_lower_b": 18,
                "arm_upper_l": -8 - 80 * lift, "arm_lower_l": 12, "arm_upper_r": 8 + 80 * lift, "arm_lower_r": -12}
        if carry and nm not in ("spin", "trip"):
            pose.update(arm_upper_f=15, arm_lower_f=-15, arm_upper_b=10, arm_lower_b=-10, arm_upper_r=10, arm_lower_r=-10, arm_upper_l=-10, arm_lower_l=10)
        keys.append({"t": round(t, 4), "ease": "linear", "x": round(xpos(t) + xo, 2), "y": round(floor - 107 * S + dy, 2), "scale": round(S, 5),
                     "rot": round(rot, 3), "pose": {n: round(DES(val), 2) for n, val in pose.items()}})
    # screen faces (30 fps exact): calm -> csv face at the note time, worried while tripping, wide_shock 2 frames per beep
    base = face if face else "calm"; ft = face_time(note, base); tk, last = [], None
    for k in range(int(round(dur * 30)) + 1):
        t = k / 30; i = next((j for j, w in enumerate(W_) if t < w[2]), len(W_) - 1); q, t0, t1 = W_[i]; nm = q.split(":")[0]
        fc = base if t >= ft - 1e-6 else "calm"
        if nm == "trip" and fc in ("calm", "happy"): fc = "worried"
        if nm == "shock" and t - t0 < 0.6: fc = "wide_shock"
        if any(0 <= t - tb < 2 / 30 - 1e-6 for tb in beeps): fc = "wide_shock"
        if fc != last: tk.append({"t": round(t, 4), "swap": {"screen": f"screen_{fc}.png"}}); last = fc
    if blk: tk += [{"t": 0.0, "hide": ["screen"]}, {"t": float(blk.group(1)), "hide": []}]
    tk += [{"t": t_, "view": v, "flip": f} for t_, v, f in ev[1:]]
    actor = {"char": "pip", "view": view0, "flip": ev[0][2], "z": z, "keys": keys + tk}
    att = [{"prop": carry[0], "t0": 0.0, "t1": dur, "hand": "arm_lower_f" if sv(view0) else "arm_lower_r", "grip_local": PIP_GRIP, "verb": "carry"}] if carry else []
    beats = [("roll", round(m0 + (m1 - m0) * j / 6, 3)) for m0, m1, *_ in moves for j in range(6)]
    hits = [round(t0 + min(0.2, 0.15 * (t1 - t0)) + min(0.2, 0.15 * (t1 - t0)), 3) for q, t0, t1 in W_ if q == "trip"]
    hits += [round(t0 + 0.25 + max(0.9, min(1.4, 0.7 * (t1 - t0))), 3) for q, t0, t1 in W_ if q == "moon_jump"]
    post = [{"type": "pip_beep", "actor": idx, "times": beeps}] if beeps else []
    return {"actor": actor, "attach": att, "sit": None, "windows": W_, "beats": beats, "hits": hits, "post": post}


# ---------------- new fx (built here, drawn in Shot7._post before titles / fades) ----------------
def fx10(f, L):
    sid, note, dur, plate, close, results = L["sid"], L["note"], L["dur"], L["plate"], L["close"], L["results"]
    d = {"type": f, "seed": 31 + FX10.index(f) + int(sid[2:])}
    if f == "stars_twinkle": d.update(n=26 if close else 70, ymax=0.4)
    elif f == "meteor":
        ts = [x for x in cue_times(sid, "impact")] + [x + 0.7 for x in cue_times(sid, "meteor_fly")]
        d["times"] = sorted(ts) or [round(0.15 * dur + k * 1.3, 2) for k in range(max(1, int(0.85 * dur / 1.3)))]
    elif f == "alarm_flash":
        ts = cue_times(sid, "alarm"); d.update(period=1.0, t0=(ts[0] if ts else 0.0), pre=plate.endswith("_alarm") or not ts)
    elif f == "sparks":
        ts = cue_times(sid, "sparks"); d["times"] = ts or [round(0.2 * dur + 0.9 * k, 2) for k in range(max(1, int(0.8 * dur / 0.9)))]
        pj = [k for k, a in enumerate(L["spec"]["actors"]) if a.get("char") == "pip"]
        if close: d["origin"] = [0.55 * W, 0.5 * H]
        elif not plate.startswith("array") and pj: d["actor"] = pj[0]
        else: d["origin"] = hot_spot(plate)
        d["g"] = 300 if plate.startswith(("surface", "array")) else 900
    elif f == "dust_lowg":
        ev = []
        if close: ev = [(round(0.1 + 0.9 * k, 2), 960 + 500 * math.sin(1.7 * k), 1010.0, 0.6) for k in range(int(dur / 0.9))]
        for r in results:
            for nm_, tb in list(r.get("beats", [])) + [("hit", h) for h in r.get("hits", [])]:
                if nm_ in ("moon_jump", "jump", "run", "trip", "fall", "hit", "roll"):
                    ev.append((tb, key_xy(r["actor"], tb)[0], L["floor"], 1.0 if nm_ in ("hit", "moon_jump") else 0.5))
        if not ev: ev = [(round(0.2 + 1.5 * k, 2), 300.0 + (k * 617) % 1300, float(L["floor"]), 0.4) for k in range(max(1, int(dur / 1.5)))]
        d["events"] = ev
    elif f == "glitch":
        ts = [float(x) for x in re.findall(r"glitch[^.،]{0,40}?عند\s*" + NUM, note)] + [float(x) for x in re.findall(r"عند\s*" + NUM + r"\s*ث[^.،]{0,30}?glitch", note)]
        d["times"] = sorted(set(ts + cue_times(sid, "beep_error"))) or [round(0.3 * dur, 2), round(0.7 * dur, 2)]
    elif f == "power_up":
        m0 = re.search(r"(?:الأول|يبدأ|تشتغل|تعود)[^.،]{0,30}?عند\s*" + NUM, note) or re.search(r"عند\s*" + NUM, note)
        t0 = float(m0.group(1)) if m0 else 0.3; m1 = re.search(r"حتى\s*" + NUM, note); ms = re.search(r"كل\s*" + NUM, note)
        t1 = float(m1.group(1)) if m1 and t0 < float(m1.group(1)) < t0 + 4 else t0 + 1.5; st = float(ms.group(1)) if ms else 0.5
        pu = cue_times(sid, "power_up")
        if pu and not m0: t0 = pu[0]; t1 = t0 + 1.5
        d.update(t0=t0, t1=t1, n=max(2, int(round((t1 - t0) / st)) + 1), dark=0.3)
    elif f == "hologram":
        d.update(c=[0.68 * W, 0.36 * H] if close else ([0.3 * W, 0.45 * H] if plate == "window_earth" else [0.5 * W, 0.4 * H]), r=200 if close else 105)
    return [d]


def fx10_draw(s, im, t, F):
    scr, z = s._scr(t); k = s.k
    def P(x, y):
        q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
    arr = None
    for f in F:
        ty = f["type"]
        if ty == "power_up" and t < f["t1"] + 0.4:
            if arr is None: arr = np.asarray(im, np.float32).copy()
            n, xs = f["n"], np.arange(s.W); m = np.full(s.W, f["dark"], np.float32)
            for j in range(n):
                tj = f["t0"] + (f["t1"] - f["t0"]) * j / max(1, n - 1)
                if t < tj: continue
                fl = 1.0 if t - tj > 0.2 else 0.55 + 0.45 * (int((t - tj) * 30) % 2)
                m[(xs >= s.W * j / n) & (xs < s.W * (j + 1) / n)] = f["dark"] + (1 - f["dark"]) * _cl((t - tj) / 0.15) * fl
            m = np.convolve(np.pad(m, 90, mode="edge"), np.ones(181) / 181, "valid")
            arr *= m[None, :, None]
        elif ty == "alarm_flash" and (f["pre"] or t >= f["t0"]):
            if arr is None: arr = np.asarray(im, np.float32).copy()
            a = (0.5 + 0.5 * math.cos(2 * math.pi * ((t - f["t0"]) / f["period"]))) ** 2 * 0.2
            A = (a * (0.35 + 0.65 * s.vig))[..., None].astype(np.float32); arr[:] = arr * (1 - A) + A * np.array([255, 36, 28], np.float32)
    if arr is not None: im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    ov = Image.new("RGBA", (s.W, s.H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov); used = False
    for f in F:
        ty, rng = f["type"], np.random.default_rng(f.get("seed", 7))
        if ty == "stars_twinkle":
            n = f["n"]; X = rng.uniform(0, s.W, n); Y = rng.uniform(0.02 * s.H, f["ymax"] * s.H, n); per = rng.uniform(1.2, 3.2, n); ph = rng.uniform(0, 6.3, n)
            for j in range(n):
                b = max(0.0, math.sin(2 * math.pi * t / per[j] + ph[j])) ** 3
                if b < 0.05: continue
                L_ = (2 + 6 * b) * k; c = (235, 240, 255, int(255 * b))
                d.line([(X[j] - L_, Y[j]), (X[j] + L_, Y[j])], fill=c, width=1); d.line([(X[j], Y[j] - L_), (X[j], Y[j] + L_)], fill=c, width=1)
                d.ellipse([X[j] - 1.5 * k, Y[j] - 1.5 * k, X[j] + 1.5 * k, Y[j] + 1.5 * k], fill=(255, 255, 255, int(255 * b)))
            used = True
        elif ty == "meteor":
            for j, tm in enumerate(f["times"]):
                u = (t - (tm - 0.7)) / 0.7; r2 = np.random.default_rng(f["seed"] * 100 + j)
                x0, y0 = r2.uniform(0.5, 1.1) * s.W, r2.uniform(-0.05, 0.12) * s.H; dx, dy = -r2.uniform(0.4, 0.6) * s.W, r2.uniform(0.35, 0.5) * s.H
                if not (0 <= u <= 1.25): continue
                uh = min(1.0, u); fa = 1.0 if u <= 1 else 1 - (u - 1) / 0.25; hx, hy = x0 + dx * uh, y0 + dy * uh
                for q in range(10):
                    ua, ub = max(0.0, uh - 0.035 * (q + 1)), max(0.0, uh - 0.035 * q)
                    d.line([(x0 + dx * ua, y0 + dy * ua), (x0 + dx * ub, y0 + dy * ub)], fill=(255, 200 - 10 * q, 140 - 10 * q, int(230 * fa * (1 - q / 10))), width=max(1, round((5 - 0.4 * q) * k)))
                r_ = 6 * k; d.ellipse([hx - 2 * r_, hy - 2 * r_, hx + 2 * r_, hy + 2 * r_], fill=(255, 190, 120, int(90 * fa))); d.ellipse([hx - r_, hy - r_, hx + r_, hy + r_], fill=(255, 250, 225, int(255 * fa)))
            used = True
        elif ty == "sparks":
            for j, tb in enumerate(f["times"]):
                tau = t - tb
                if not (0 <= tau < 0.7): continue
                if "actor" in f:
                    a = s.actors[f["actor"]]; ox, oy = P(*a.point(t, "head", 0.5)) if a.t0 <= t < a.t1 else (s.W / 2, s.H / 2)
                else: ox, oy = P(*f["origin"])
                r2 = np.random.default_rng(f["seed"] * 100 + j); fa = 1 - tau / 0.7
                if tau < 0.08: d.ellipse([ox - 26 * k, oy - 26 * k, ox + 26 * k, oy + 26 * k], fill=(255, 240, 180, int(200 * (1 - tau / 0.08))))
                for q in range(20):
                    an = r2.uniform(-math.pi * 0.95, -math.pi * 0.05); sp = r2.uniform(250, 650) * k * z
                    vx, vy = sp * math.cos(an), sp * math.sin(an); px, py = ox + vx * tau, oy + vy * tau + 0.5 * f["g"] * k * z * tau * tau
                    vyy = vy + f["g"] * k * z * tau; nn = math.hypot(vx, vyy) or 1
                    d.line([(px, py), (px - 14 * k * vx / nn, py - 14 * k * vyy / nn)], fill=(255, int(180 + 70 * r2.random()), 90, int(255 * fa)), width=max(1, round(2 * k)))
            used = True
        elif ty == "dust_lowg":
            for j, (te, x, y, stv) in enumerate(f["events"]):
                tau = t - te
                if not (0 <= tau < 3.2): continue
                r2 = np.random.default_rng(f["seed"] * 1000 + j); n = int(14 * stv) + 4; fa = 1 - tau / 3.2
                for q in range(n):
                    vx, vy = r2.uniform(-90, 90), r2.uniform(-150, -40); g = 45.0
                    yy = min(y, y - 6 + vy * tau + 0.5 * g * tau * tau); px, py = P(x + vx * tau, yy); rr = r2.uniform(4, 9) * z * k * (1 + 0.4 * tau)
                    d.ellipse([px - rr, py - 0.7 * rr, px + rr, py + 0.7 * rr], fill=(178, 175, 168, int(130 * fa)))
            used = True
        elif ty == "hologram":
            cx, cy = P(*f["c"]); r = f["r"] * z * k; fl = 0.6 + 0.1 * math.sin(13 * t) - (0.3 if int(t * 30) % 47 == 0 else 0)
            c = lambda al: (90, 230, 255, int(al * fl))
            d.polygon([(cx - 0.25 * r, cy + 1.7 * r), (cx + 0.25 * r, cy + 1.7 * r), (cx + r, cy + 0.2 * r), (cx - r, cy + 0.2 * r)], fill=c(35))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=c(220), width=max(1, round(2 * k)))
            for q in (-0.6, -0.3, 0.0, 0.3, 0.6):
                w_ = r * math.sqrt(1 - q * q); d.ellipse([cx - w_, cy + q * r - 0.18 * w_, cx + w_, cy + q * r + 0.18 * w_], outline=c(140), width=1)
            for q in range(4):
                w_ = abs(math.cos(0.9 * t + q * math.pi / 4)) * r; d.ellipse([cx - w_, cy - r, cx + w_, cy + r], outline=c(120), width=1)
            for yy in range(int(cy - r), int(cy + r), max(3, round(6 * k))): d.line([(cx - r, yy), (cx + r, yy)], fill=c(18), width=1)
            used = True
        elif ty == "pip_beep":
            a = s.actors[f["actor"]]
            for tb in f["times"]:
                tau = t - tb
                if not (0 <= tau < 0.3) or not (a.t0 <= t < a.t1) or "antenna" not in a.cur(t)[0].parts: continue
                ax, ay = P(*a.point(t, "antenna", 1.0)); sc = a.val("scale", t, 1.0) * z * k; fa = 1 - tau / 0.3
                for rr, al in ((26, 70), (14, 160), (6, 255)): d.ellipse([ax - rr * sc, ay - rr * sc, ax + rr * sc, ay + rr * sc], fill=(255, 236, 120, int(al * fa)))
                rr = (12 + 70 * tau) * sc; d.ellipse([ax - rr, ay - rr, ax + rr, ay + rr], outline=(255, 240, 160, int(200 * fa)), width=max(1, round(2 * k)))
            used = True
    if used: im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    for f in F:
        if f["type"] != "glitch": continue
        for tb in f["times"]:
            if 0 <= t - tb < 0.1:
                arr = np.asarray(im).copy(); r2 = np.random.default_rng(int(tb * 100) + int(t * 30))
                for _ in range(7):
                    y0 = int(r2.uniform(0, s.H - 20)); h = int(r2.uniform(8, 60) * k); arr[y0:y0 + h] = np.roll(arr[y0:y0 + h], int(r2.uniform(-45, 45) * k), axis=1)
                arr[..., 0] = np.roll(arr[..., 0], int(6 * k), axis=1); arr[..., 2] = np.roll(arr[..., 2], -int(6 * k), axis=1)
                im = Image.fromarray(arr); break
    return im


_post9 = Shot7._post
def _post10(s, im, t):
    F = [f for f in s.post if f["type"] in FX10 or f["type"] == "pip_beep"]
    if F: im = fx10_draw(s, im, t, F)
    return _post9(s, im, t)
Shot7._post = _post10


if __name__ == "__main__":
    main()
