#!/usr/bin/env python3
"""Choreography of day05 'مطر الخيزران' -> sh01..sh11.json (spec: ../../script.md; card_text from ../../timeline.json).
Extends day04/media/shots/make_shots.py (helpers pose/A/C copied as-is below) with the day05 poses, face table,
props (leaf, drops, scarf piece, kage_sword) and the new anim.py fx. Render: pipeline/anim.py (1280x720, 30fps)."""
import json
from pathlib import Path
OUT = Path(__file__).resolve().parent
PARTS = ["torso", "head", "arm_upper_f", "arm_lower_f", "arm_upper_b", "arm_lower_b",
         "leg_upper_f", "leg_lower_f", "leg_upper_b", "leg_lower_b", "sword"]
ARMS = ["arm_upper_f", "arm_lower_f", "arm_upper_b", "arm_lower_b", "sword"]
LEGS = ["leg_upper_f", "leg_lower_f", "leg_upper_b", "leg_lower_b"]
POSES = {
    "STAND": dict(arm_upper_f=10, arm_lower_f=-20, sword=150),
    "HILT": dict(arm_upper_f=15, arm_lower_f=-100, sword=150),
    "GUARD": dict(torso=5, arm_upper_f=-45, arm_lower_f=-40, sword=-20, arm_upper_b=-35, arm_lower_b=-50,
                  leg_upper_f=-20, leg_lower_f=15, leg_upper_b=20, leg_lower_b=10),
    "OVERHEAD": dict(arm_upper_f=-165, arm_lower_f=-20, arm_upper_b=-150, arm_lower_b=-30, sword=0),
    "CUT_END": dict(torso=15, arm_upper_f=-70, arm_lower_f=0, sword=0),
    "BLOCK_HIGH": dict(arm_upper_f=-130, arm_lower_f=-60, sword=60),
    "BLOCK_SIDE": dict(arm_upper_f=-80, arm_lower_f=-70, sword=-10),
    "LOW": dict(arm_upper_f=-20, arm_lower_f=-30, sword=20),
    "BOW": dict(torso=35, head=10),
    "KNEEL": dict(leg_upper_f=-80, leg_lower_f=80, leg_upper_b=10, leg_lower_b=95, head=15),
}
AT = [[0, "sword", 0.8], [1, "sword", 0.8]]


def pose(name, only=None):
    d = {p: 0.0 for p in PARTS}; d.update(POSES[name])
    return {p: d[p] for p in only} if only else d


class A:
    def __init__(s, char, x, pname="STAND", flip=False, z=0, y=650, **o):
        s.char, s.flip, s.z, s.ch, s.osc, s.hide = char, flip, z, {}, [], []
        st = dict(x=x, y=y, rot=0); st.update(pose(pname)); st.update(o)
        for c, v in st.items(): s.ch[c] = [[0.0, float(v), "io"]]

    def v(s, c): return s.ch[c][-1][1]

    def mv(s, t0, t1, pname=None, arms=None, ease="io", dx=None, dy=None, **o):
        tg = {}
        if pname: tg.update(pose(pname))
        if arms: tg.update(pose(arms, ARMS))
        if dx is not None: tg["x"] = s.v("x") + dx
        if dy is not None: tg["y"] = s.v("y") + dy
        tg.update(o)
        for c, val in tg.items():
            L = s.ch.setdefault(c, [[0.0, 0.0, "io"]])
            if L[-1][0] < t0 - 1e-6: L.append([t0, L[-1][1], "io"])
            L.append([t1, float(val), ease])
        return s

    def wob(s, ch, amp, period, t0, t1, phase=0.0):
        s.osc.append(dict(ch=ch, amp=amp, period=period, t0=t0, t1=t1, phase=phase))

    def breathe(s, t0, t1, amp=3, period=2.0, phase=0.0, tor=1.5):
        s.wob("y", amp, period, t0, t1, phase); s.wob("torso", tor, period, t0, t1, phase + 0.25)

    def run(s, t0, t1):
        s.mv(t0 - 0.1, t0 + 0.05, torso=12, y=650, leg_upper_f=0, leg_lower_f=25, leg_upper_b=0, leg_lower_b=25)
        s.wob("leg_upper_f", 35, 0.4, t0, t1); s.wob("leg_upper_b", 35, 0.4, t0, t1, 0.5)
        s.wob("leg_lower_f", 25, 0.4, t0, t1, -0.25); s.wob("leg_lower_b", 25, 0.4, t0, t1, 0.25)
        s.wob("y", 10, 0.2, t0, t1)

    def dump(s):
        g = {}
        for c, L in s.ch.items():
            for t, v, e in L:
                kk = g.setdefault((round(t, 4), e), {"t": round(t, 4), "ease": e})
                if c in ("x", "y", "rot"): kk[c] = round(v, 2)
                else: kk.setdefault("pose", {})[c] = round(v, 2)
        keys = sorted(g.values(), key=lambda a: a["t"]) + [{"t": t, "hide": h} for t, h in s.hide]
        return dict(char=s.char, flip=s.flip, z=s.z, keys=keys, osc=s.osc)


def C(t, cx, z=1.0, cy=540, e="io"): return dict(t=t, x=cx - 960, y=cy, zoom=z, ease=e)


# ======================= day05 extensions =======================
import math, sys
import numpy as np
from PIL import Image, ImageDraw
ROOT = OUT.parents[1]
sys.path.insert(0, str(ROOT.parents[1] / "pipeline")); import anim

TL = json.loads((ROOT / "timeline.json").read_text())
CARD = {sc["id"]: sc.get("card_text", "") for sc in TL["scenes"]}
START, DUR, _acc = {}, {}, 0.0
for sc in TL["scenes"]: START[sc["id"]], DUR[sc["id"]] = _acc, sc["duration"]; _acc += sc["duration"]

POSES.update({
    "CROUCH": {**POSES["GUARD"], "torso": 25, "leg_upper_f": -45, "leg_lower_f": 50, "leg_upper_b": 35, "leg_lower_b": 40},
    "DASH": dict(torso=35, head=-15, arm_upper_f=40, arm_lower_f=-15, sword=165, arm_upper_b=50,
                 leg_upper_f=-70, leg_lower_f=60, leg_upper_b=45, leg_lower_b=35),
    "SLASH_H": dict(torso=10, arm_upper_f=-95, arm_lower_f=-5, sword=0),
    "SLASH_UP": dict(torso=-10, arm_upper_f=-150, arm_lower_f=-15, sword=0),
    "THRUST_LOW": dict(torso=20, arm_upper_f=-60, arm_lower_f=-20, sword=0, leg_upper_f=-50, leg_lower_f=40),
    "POINT": dict(torso=5, arm_upper_f=-88, arm_lower_f=-2, sword=0),
    "RECOIL": dict(torso=-15, head=-10, arm_upper_f=-60, arm_lower_f=-70, arm_upper_b=-40, arm_lower_b=-60),
    "SLACK": dict(head=15, torso=8),
})
POSES["DASH_OH"] = {**POSES["DASH"], **{p: POSES["OVERHEAD"].get(p, 0) for p in ARMS}}
DY = dict(CROUCH=40, DASH=50, DASH_OH=50, THRUST_LOW=30)          # stance height (script delta-y)
FACES = {"rin": [(5.0, 18.6, "calm"), (18.6, 27.5, "fierce"), (27.5, 29.2, "shock"), (29.2, 32.0, "fierce"),
                 (32.0, 34.5, "calm"), (34.5, 41.5, "fierce"), (41.5, 55.0, "calm")],
         "kage": [(5.0, 18.6, "calm"), (18.6, 38.1, "fierce"), (38.1, 51.0, "shock"), (51.0, 55.0, "calm")]}


class B(A):
    """A + faces (writer's absolute table), part swaps, visibility window, stance height per pose"""
    def __init__(s, char, x, pname="STAND", flip=False, **o):
        o.setdefault("y", 650 + DY.get(pname, 0))
        super().__init__(char, x, pname, flip, **o)
        s.faces, s.swaps, s.t0, s.t1 = [], [], None, None

    def P(s, t0, t1, pname, ease="io", arms=None, **o):
        o.setdefault("y", 650 + DY.get(pname, 0)); return s.mv(t0, t1, pname, arms=arms, ease=ease, **o)

    def cut(s, t, pname, **o): return s.P(t, t + 0.001, pname, ease="linear", **o)   # instant pose change

    def face(s, sid):
        st, du = START[sid], DUR[sid]
        for a, b, f in FACES[s.char]:
            if b > st + 1e-6 and a < st + du - 1e-6: s.faces.append((round(max(0.0, a - st), 4), f))
        return s

    def walk(s, t0, t1):
        for ch, amp, ph in (("leg_upper_f", 20, 0), ("leg_upper_b", 20, 0.5), ("leg_lower_f", 15, -0.25), ("leg_lower_b", 15, 0.25)):
            s.wob(ch, amp, 0.8, t0, t1, ph)
        s.wob("y", 5, 0.4, t0, t1)

    def dump(s):
        d = super().dump()
        d["keys"] += [{"t": t, "face": f} for t, f in s.faces] + [{"t": t, "swap": w} for t, w in s.swaps]
        if s.t0 is not None: d["t0"] = s.t0
        if s.t1 is not None: d["t1"] = s.t1
        return d


# ---- props (drawn here, tiny, deterministic) ----
PROPS = ROOT / "media/props"; PROPS.mkdir(exist_ok=True)
def _leaf():
    im = Image.new("RGBA", (176, 64)); d = ImageDraw.Draw(im)
    d.ellipse([4, 14, 172, 50], fill=(40, 74, 56, 255)); d.polygon([(0, 32), (30, 18), (30, 46)], fill=(40, 74, 56, 255))
    d.ellipse([24, 16, 160, 28], fill=(110, 150, 210, 200)); d.line([(10, 32), (168, 32)], fill=(120, 170, 140, 255), width=4)
    im.resize((44, 16), Image.LANCZOS).save(PROPS / "leaf.png")
def _drop(px, name):
    S = 8; w, h = px * S, int(px * 1.5) * S; im = Image.new("RGBA", (w, h)); d = ImageDraw.Draw(im)
    d.ellipse([0, h - w, w, h], fill=(170, 200, 255, 150)); d.polygon([(w / 2, 0), (0.07 * w, h - w / 2), (0.93 * w, h - w / 2)], fill=(170, 200, 255, 150))
    d.ellipse([w * 0.26, h - w * 0.74, w * 0.5, h - w * 0.5], fill=(255, 252, 230, 245))         # tiny moon reflection
    d.arc([w * 0.1, h - w * 0.92, w * 0.9, h - w * 0.08], 200, 340, fill=(235, 245, 255, 230), width=S)
    im.resize((px, int(px * 1.5)), Image.LANCZOS).save(PROPS / name)
def _scarf():
    S = 4; w, h = 110 * S, 34 * S; im = Image.new("RGBA", (w, h)); d = ImageDraw.Draw(im)
    top = [(x, h * 0.22 + h * 0.12 * math.sin(x / w * 3 * math.pi)) for x in range(0, w, 8)]
    bot = [(x, h * 0.78 + h * 0.12 * math.sin(x / w * 3 * math.pi + 0.6) - (x / w) * h * 0.25) for x in range(w - 1, -1, -8)]
    d.polygon(top + bot, fill=(238, 242, 255, 255), outline=(26, 30, 48, 255)); d.line(top, fill=(127, 168, 255, 255), width=3 * S)
    im.resize((110, 34), Image.LANCZOS).save(PROPS / "scarf_piece.png")
_leaf(); _drop(14, "drop14.png"); _drop(24, "drop24.png"); _scarf()


def prop(img, keys, t0=0.0, t1=None, z=5, osc=(), pivot=None, flip=False, part=None):
    d = dict(t0=t0, z=z, flip=flip, keys=keys, osc=list(osc))
    if part: d.update(prop_part=part, origin="center")
    else: d["image"] = f"media/props/{img}"
    if t1 is not None: d["t1"] = t1
    if pivot: d["pivot"] = pivot
    return d
def K(t, x, y, rot=0.0, e="io", **o): return dict(t=t, x=x, y=y, rot=rot, ease=e, **o)
def RAIN(**o): return dict(type="rain", **o)
def TITLE(txt, t, r1, x, y, size, out=None):
    d = dict(type="text", text=txt, t=t, fade_in=0.01, fade=0.7, reveal=[t, r1], x=x, y=y, size=size,
             color="#F4F6FF", stroke="#7FA8FF", stroke_w=3)
    if out is not None: d["out"] = out
    return d
def CLASH(t, n=14, size=1.0, shake=None, sd=0.15):
    L = [dict(type="spark", t=t, n=n, size=size, at=AT),
         dict(type="spark", t=t, n=max(3, n // 2), size=size * 0.7, at=AT, color="#CFE8FF", core=False, seed=int(t * 100) + 3)]
    if shake: L.append(dict(type="shake", t=t, dur=sd, amp=shake))
    return L
def SPLASH(t, x, y=958, n=10): return dict(type="spark", t=t, x=x, y=y, n=n, size=0.55, up=True, core=False, color="#3A4A5A", seed=int(t * 100) + 11)

SPECS = {}
def shot(name, cam, actors, fx, props=(), **extra):
    d = dict(duration=DUR[name], size=[1280, 720], fps=30, world_dy=0, camera=cam,
             actors=[a.dump() for a in actors] + list(props), fx=fx, **extra)
    (OUT / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1)); SPECS[name] = d


# ---- geometry from the real rigs (sword tip, neck, rin's eye, landing pose of the flying sword) ----
CH = {c: anim.Char(ROOT / f"media/chars/{c}", 1.0) for c in ("rin", "kage")}
def wpt(c, x, y, pz, flip, part, local=None):
    ch = CH[c]; Ms = ch.world(lambda n: pz.get(n, 0.0), x, y, 0.0, flip); q = local or ch.parts[part]["tip"]
    v = Ms[part] @ np.array([q[0], q[1], 1.0]); return float(v[0]), float(v[1])
TIPX, _ = wpt("rin", 1260, 650, pose("POINT"), False, "sword")
NX, _ = wpt("kage", 0, 650, pose("RECOIL"), True, "head", CH["kage"].parts["head"]["pivot"])
KX = round(max(1260 + 360, TIPX + 40 - NX))                      # blade tip stops 40 px before kage's neck
_ha = np.asarray(Image.open(ROOT / "media/chars/rin/head_fierce.png").convert("RGBA"))[:, :, 3]
_ys, _xs = (_ha > 40).nonzero(); EYE = [0, "head", float((_xs.min() + _xs.max()) / 2 + 20), float((_ys.min() + _ys.max()) / 2 - 10)]
_sw = CH["kage"].parts["sword"]; _pv, _tp = _sw["pivot"], _sw["tip"]
SL = math.hypot(_tp[0] - _pv[0], _tp[1] - _pv[1]); BASE = math.degrees(math.atan2(_tp[1] - _pv[1], _tp[0] - _pv[0]))
_cut = {**pose("GUARD"), **pose("CUT_END", ARMS), "torso": 15}
_p0, _t0 = wpt("kage", 1620, 650, _cut, True, "sword", _pv), wpt("kage", 1620, 650, _cut, True, "sword", _tp)
A_W = math.degrees(math.atan2(_t0[1] - _p0[1], _t0[0] - _p0[0]))
ROT0 = 180 - A_W - BASE                                           # flip: screen angle = 180 - (base + rot)
LAND = 80                                                         # blade direction when stuck: tip down, slightly forward
ROTL = 180 - LAND - BASE
while ROTL < ROT0 + 700: ROTL += 360
C0 = ((_p0[0] + _t0[0]) / 2, (_p0[1] + _t0[1]) / 2)
LANDC = (1900.0, 990 - SL / 2 * math.sin(math.radians(LAND)))     # tip buried ~30 px below the feet line (960)
TIP_LAND_X = LANDC[0] + SL / 2 * math.cos(math.radians(LAND))
SWORD_REST = [K(0, round(LANDC[0], 1), round(LANDC[1], 1), round(ROTL, 1))]


def CR(t, cx, z=1.0, cy=540, e="io", rot=0.0): return dict(C(t, cx, z, cy, e), rot=rot)   # camera key with dutch tilt


# ================= shots =================
# sh01 - rainy bamboo night, title
shot("sh01", [C(0, 1440, 1.15), C(5.0, 1440, 1.0, e="out")], [],
     [RAIN(), dict(type="fade_in", t=0, dur=0.6), TITLE(CARD["sh01"], 0.8, 1.8, 960, 470, 140, out=3.8)])

# sh02 - silent face-off, a leaf falls between them
rin = B("rin", 600).face("sh02"); kage = B("kage", 2280, flip=True).face("sh02")
rin.breathe(0, 6, period=2.2); kage.breathe(0, 6, period=2.2, phase=0.5)
kage.mv(2.0, 2.6, arms="HILT"); rin.mv(3.0, 3.6, arms="HILT")
shot("sh02", [C(0, 1440, 1.0), C(6.0, 1440, 1.05)], [rin, kage], [RAIN()],
     [prop("leaf.png", [K(1.5, 1500, 250), K(5.5, 1380, 760, e="linear"), K(6.0, 1372, 800, e="linear")], t0=1.5,
           osc=[dict(ch="rot", amp=40, period=1.0, t0=1.5, t1=6.0)])], twos=True)

# sh03 - rin's eyes, drop, glint + zoom jump
shot("sh03", [C(0, 960, 1.0), C(2.6, 960, 1.12, e="linear"), C(2.7, 960, 1.22, e="out"), C(4.0, 960, 1.22)], [],
     [RAIN(density=0.7, back=False, ground=False), dict(type="glint", t=2.6, x=1180, y=520, size=90)],
     [prop("drop14.png", [K(1.2, 700, 200), K(2.6, 700, 900, e="linear")], t0=1.2, t1=2.7)], bg_image="media/closeups/rin_eyes.png")

# sh04 - the mask, drop slides, eye slit glows red
EYE_K = (1180, 500)
shot("sh04", [{"t": 0, "x": 60, "zoom": 1.1}, {"t": 1.8, "zoom": 1.1}, {"t": 1.9, "zoom": 1.2, "ease": "out"}, {"t": 3.0, "x": -60, "ease": "linear"}], [],
     [RAIN(density=0.7, back=False, ground=False), dict(type="glow", t=1.8, x=EYE_K[0], y=EYE_K[1], rx=55, ry=11, rise=0.15)],
     [prop("drop14.png", [K(0.3, 1100, 380), K(2.0, 1080, 700)], t0=0.3)], bg_image="media/closeups/kage_mask.png")

# sh05 - draw, crouch (rain slows), dash on speed background, clash 1 at 3.8
rin = B("rin", 600, "HILT").face("sh05"); kage = B("kage", 2280, "HILT", flip=True).face("sh05")
for a in (rin, kage):
    a.P(0.6, 1.0, "GUARD", ease="out"); a.P(1.6, 2.4, "CROUCH"); a.cut(2.4, "DASH"); a.P(3.6, 3.8, "SLASH_H", ease="in")
rin.mv(2.4, 3.6, x=1260, ease="in"); kage.mv(2.4, 3.6, x=1620, ease="in")
rin.wob("x", 4, 0.2, 3.8, 5.0); kage.wob("x", 4, 0.2, 3.8, 5.0, 0.5)
shot("sh05", [CR(0, 1440, 1.0), CR(2.4, 1440, 1.0), CR(2.7, 1440, 1.06, e="out", rot=-5), CR(3.6, 1440, 1.18, e="in", rot=-5), CR(3.8, 1440, 1.2, e="out"), CR(5.0, 1440, 1.3, e="linear")], [rin, kage],   # dutch tilt during the dash
     [RAIN(speed=[[0, 1], [1.6, 1], [2.4, 0.3], [2.401, 1]]), dict(type="glint", t=0.9, at=[[0, "sword", 0.5]], size=70),
      dict(type="speedbg", t=2.4, dur=1.3, mode="horizontal"),
      *CLASH(3.8, 16, 1.1, shake=12, sd=0.25), dict(type="flash", t=3.8, dur=0.08, amp=0.25),
      *[dict(type="spark", t=tt, n=5, size=0.45, at=AT) for tt in (4.1, 4.4, 4.7)]], twos=True)

# sh06 - four clashes, the close cut through rin's scarf
rin = B("rin", 1260, "SLASH_H").face("sh06"); kage = B("kage", 1620, "SLASH_H", flip=True).face("sh06")
rin.mv(0, 0.4, x=1250, ease="out"); rin.P(0, 0.3, "GUARD", ease="out")
kage.mv(0, 0.4, x=1610, ease="out"); kage.P(0, 0.4, "GUARD", arms="OVERHEAD", ease="out")
kage.P(0.4, 0.6, "GUARD", arms="CUT_END", torso=15, ease="in"); rin.P(0.3, 0.55, "GUARD", arms="BLOCK_HIGH", ease="out")      # clash 2
rin.P(0.7, 1.3, "GUARD"); rin.mv(1.0, 1.3, x=1300); rin.P(1.3, 1.5, "GUARD", arms="SLASH_H", torso=10, ease="in")         # clash 3
kage.mv(1.1, 1.4, x=1650); kage.P(1.1, 1.4, "GUARD", arms="BLOCK_SIDE", ease="out")
kage.mv(2.1, 2.4, x=1600, ease="in"); kage.P(2.1, 2.4, "THRUST_LOW", ease="in")                                            # clash 4
rin.mv(2.0, 2.35, x=1260); rin.P(2.0, 2.35, "GUARD", arms="LOW", ease="out")
rin.mv(2.8, 3.3, x=1280); rin.P(2.8, 3.3, "GUARD", arms="OVERHEAD", ease="out"); rin.P(3.3, 3.6, "GUARD", arms="CUT_END", torso=15, ease="in")
kage.mv(3.0, 3.5, x=1620); kage.P(3.0, 3.5, "GUARD", arms="BLOCK_HIGH", ease="out")                                         # clash 5
rin.mv(3.6, 4.3, y=670)
rin.mv(4.3, 4.5, x=1140, ease="out"); kage.P(4.3, 4.35, "GUARD")
kage.mv(4.35, 4.5, x=1520, ease="in"); kage.P(4.35, 4.5, "GUARD", arms="SLASH_H", torso=10, ease="in")                     # close cut
rin.mv(4.45, 4.55, head=-10, torso=-12, ease="out")
kage.mv(4.8, 5.6, x=1800); kage.P(4.8, 5.6, "GUARD"); rin.mv(4.8, 5.6, x=1080); rin.P(4.8, 5.6, "GUARD", y=670)
if (ROOT / "media/chars/rin/scarf_cut.png").exists(): rin.swaps.append((4.55, {"scarf": "scarf_cut.png"}))
shot("sh06", [C(0, 1440, 1.2), C(0.6, 1460, 1.2), C(1.5, 1420, 1.2), C(2.4, 1465, 1.2), C(3.6, 1415, 1.2), C(4.5, 1440, 1.2),
              C(4.8, 1440, 1.2), C(7.0, 1440, 1.0)], [rin, kage],
     [RAIN(), *CLASH(0.6, 12, shake=8), *CLASH(1.5, 12, shake=8), *CLASH(2.4, 12, shake=6), *CLASH(3.6, 22, 1.4, shake=12, sd=0.25),
      *[dict(type="spark", t=round(3.7 + 0.1 * i, 2), n=4, size=0.4, at=AT) for i in range(6)], SPLASH(4.4, 1140)],
     [prop("scarf_piece.png", [K(4.55, 1250, 440), K(5.4, 1340, 500, 30, "linear"), K(7.0, 1500, 700, 80, "linear")], t0=4.55,
           osc=[dict(ch="rot", amp=25, period=0.7, t0=4.55, t1=7.0)])], twos=True)

# sh07 - breathing, rin closes his eyes, cloud over the moon, lightning
# depth/over-the-shoulder: kage near & huge in the foreground, rin small in the distance
rin = B("rin", 1080, "LOW", y=650, torso=20, scale=0.8).face("sh07"); kage = B("kage", 1900, "GUARD", flip=True, z=10, y=860, scale=1.75).face("sh07")
rin.wob("torso", 4, 0.8, 0, 2.6); rin.wob("y", 6, 0.8, 0, 2.6, 0.25)
rin.P(2.0, 3.0, "GUARD", y=630); rin.P(5.5, 6.0, "CROUCH", ease="out", y=662)
kage.wob("y", 3, 1.0, 0, 6); kage.P(4.0, 4.6, "GUARD", arms="OVERHEAD", y=860)
shot("sh07", [C(0, 1440, 1.0), C(6.0, 1440, 1.08, e="linear")], [rin, kage],
     [RAIN(), dict(type="bright", layer=0, keys=[[0, 1.0], [1.0, 1.0], [3.0, 0.8], [5.4, 0.8], [5.41, 1.0]]),
      dict(type="glint", t=4.5, local=EYE, size=55, dur=0.2), dict(type="flash", t=5.4, dur=0.1, amp=0.35)],
     [prop("scarf_piece.png", [K(0, 1500, 700, 80), K(1.0, 1620, 948, 170, "in")], osc=[dict(ch="rot", amp=25, period=0.7, t0=0, t1=1.0)])], twos=True)

# sh08 - the decisive pass: impact frame, kage's sword flies, the blade stops at his throat
rin = B("rin", 1080, "CROUCH").face("sh08"); kage = B("kage", 1800, "GUARD", flip=True, **pose("OVERHEAD", ARMS)).face("sh08")
kage.wob("y", 3, 1.0, 0, 1.2)
rin.cut(1.2, "DASH"); kage.cut(1.2, "DASH_OH")
rin.mv(1.2, 1.75, x=1260, ease="in"); kage.mv(1.2, 1.75, x=1620, ease="in")
rin.P(1.75, 1.85, "LOW", ease="out"); rin.P(1.85, 2.0, "GUARD", arms="SLASH_UP", torso=-10, ease="in")
kage.P(1.75, 2.0, "GUARD", arms="CUT_END", torso=15, ease="in")
kage.hide.append((2.067, ["sword"]))                                                       # hit-stop 2.0-2.5: no keys
kage.P(2.5, 3.0, "RECOIL", ease="out"); kage.mv(2.5, 3.0, x=KX, ease="out"); rin.P(2.5, 3.1, "POINT")
kage.P(4.0, 4.6, "SLACK")
FLY = [K(2.067, round(C0[0], 1), round(C0[1], 1), round(ROT0, 1)), K(2.4, 1520, 400, round(ROT0 + 240, 1), "out"),
       K(2.9, 1640, 450, round(ROT0 + 480, 1), "linear"), K(3.5, round(LANDC[0], 1), round(LANDC[1], 1), round(ROTL, 1), "in")]
shot("sh08", [C(0, 1440, 1.0), C(1.2, 1440, 1.06, e="linear"), C(1.9, 1440, 1.25, e="out"), C(3.2, 1440, 1.25), C(7.0, 1520, 1.4)], [rin, kage],
     [RAIN(), dict(type="speedbg", t=1.2, dur=0.65, mode="radial", cx=960, cy=470), dict(type="impact", t=2.0, line=[1300, 640, 1580, 300]),
      *CLASH(2.0, 26, 1.5), dict(type="flash", t=2.067, dur=0.13, amp=0.35), dict(type="shake", t=2.0, dur=0.35, amp=18),
      SPLASH(3.5, round(TIP_LAND_X), 962, 12), dict(type="shake", t=3.5, dur=0.1, amp=4)],
     [prop(None, FLY, t0=2.067, z=6, flip=True, part=["kage", "sword"])], twos=True)

# sh09 - a raindrop on the blade
shot("sh09", [C(0, 960, 1.0), C(5.0, 960, 1.15, e="out")], [],
     [RAIN(density=0.4, speed=0.25, back=False, ground=False), dict(type="glint", t=2.0, x=1000, y=530, size=80),
      dict(type="spark", t=2.0, x=1000, y=528, n=6, size=0.5, up=True, core=False, color="#CFE8FF", speed=0.7)],
     [prop("drop24.png", [K(0, 1000, 120), K(2.0, 1000, 528, e="in", sx=1, sy=1), K(2.05, 1000, 528, e="out", sx=1.3, sy=0.6),
                          K(2.15, 1000, 528, e="out", sx=1, sy=1), K(4.6, 1560, 540, e="in", sx=1, sy=1),
                          K(5.0, 1560, 700, e="in", sx=0.5, sy=0.5)], pivot=[12, 35])], bg_image="media/closeups/blade_drop.png")

# sh10 - sheathe, kage kneels and bows, rin turns and walks away
rin = B("rin", 1260, "POINT", scale=1.1).face("sh10"); rin.t1 = 3.5   # low angle on the victor
kage = B("kage", KX, "SLACK", flip=True).face("sh10"); kage.hide.append((0.0, ["sword"]))
rin.P(0.8, 1.6, "HILT")
kage.P(1.0, 1.8, "KNEEL", y=790, torso=8); kage.mv(3.0, 3.6, torso=35, head=10)
rin2 = B("rin", 1260, "HILT", flip=True).face("sh10"); rin2.t0 = 3.5
rin2.mv(3.6, 7.0, x=800, ease="linear"); rin2.walk(3.6, 7.0)
shot("sh10", [CR(0, 1330, 1.5, 450, rot=3), CR(3.0, 1350, 1.55, 440, e="linear", rot=3), CR(3.499, 1350, 1.55, 440, rot=3), CR(3.5, 1440, 1.1, e="step"), CR(5.0, 1440, 1.1), CR(7.0, 1300, 1.1)], [rin, kage, rin2],
     [RAIN(), dict(type="glint", t=1.6, at=[[0, "torso", 0.0]], size=50), dict(type="shake", t=1.6, dur=0.1, amp=3)],
     [prop(None, SWORD_REST, z=6, flip=True, part=["kage", "sword"])], twos=True)

# sh11 - the moon, rain eases, "the end"
shot("sh11", [C(0, 1440, 1.0), C(3.0, 1900, 1.1)], [],
     [RAIN(density=[[0, 1.0], [3.0, 0.2]]), TITLE(CARD["sh11"], 1.6, 2.4, 960, 500, 115), dict(type="fade_out", t=4.2, dur=0.8)])


# ================= checks (script tables) =================
if __name__ == "__main__":
    print(f"KX={KX} tipx={TIPX:.0f} sword L={SL:.0f} rot0={ROT0:.0f} rotL={ROTL:.0f} land={LANDC}")
    shots = {n: anim.Shot(json.loads(json.dumps(sp)), ROOT, ROOT / "media/chars", ROOT / "media/bg") for n, sp in SPECS.items()}
    def bodyx(a, t):
        tq = math.floor(t * 15 + 1e-6) / 15; Ms = a.world(tq); xs = []
        for n in ("torso", "head"):
            al = a.char.parts[n]["sp"].alpha; ys, xx = (al > 40).nonzero()
            for cx_, cy_ in ((xx.min(), ys.min()), (xx.max(), ys.min()), (xx.min(), ys.max()), (xx.max(), ys.max())):
                xs.append((Ms[n] @ np.array([cx_, cy_, 1.0]))[0])
        return min(xs), max(xs)
    for n, t, rin_i in (("sh05", 3.8, 0), ("sh06", 0.6, 0), ("sh06", 1.5, 0), ("sh06", 2.4, 0), ("sh06", 3.6, 0), ("sh06", 4.5, 0), ("sh08", 2.0, 0), ("sh08", 3.1, 0)):
        S = shots[n]; r, k_ = S.actors[0], S.actors[1]
        gap = bodyx(k_, t)[0] - bodyx(r, t)[1]
        print(f"contact {n} t={t} abs={START[n] + t:.1f} hipD={k_.val('x', t) - r.val('x', t):.0f} torso/head gap={gap:.0f}")
    for n, S in shots.items():
        for a in S.actors:
            if a.char is not None: continue
            nin = 0
            for i in range(round(S.dur * 30)):
                t = i / 30
                if not (a.t0 - 1e-9 <= t < a.t1): continue
                cx, cy, z = S.camera(t); x, y = a.val("x", t), a.val("y", t)
                sx, sy = (x - cx) * z + 960, (y - cy) * z + 540
                nin += 640 <= sx <= 1280 and 360 <= sy <= 720
            print(f"flying {n} {S.S['actors'][S.actors.index(a)].get('image', 'kage_sword')}: {nin / 30:.2f}s in middle third")
    print("faces:", {n: [(a['char'], [(k['t'], k['face']) for k in a['keys'] if 'face' in k]) for a in sp['actors'] if 'char' in a] for n, sp in SPECS.items() if sp['actors'] and any('char' in a for a in sp['actors'])})
