#!/usr/bin/env python3
"""Choreography of day06 'هانا تشرح: 5 أيام من التعلّم' -> sh01..sh09.json (spec: ../../script.md).
Starts from day05/media/shots/make_shots.py (builder A/B -> H, C(), shot()) and adds: rig views side|q34|front, talk,
squash (sx/sy), chart/smear/leaves fx, aim/IK computed from the real rigs, foreground desks layer.
Angles = engine convention (positive = clockwise on screen). The designer's notes use positive = counter-clockwise,
so his numbers pass through DES() - the only place both conventions meet.
World = the art (2880x1080): floor/wall seam y 720. Designer: feet ~900 / hip 521, but then the shoes sat exactly on the front
desks' top (866) and she read as standing ON the desks -> hip 556 (feet ~935, shoes hidden behind the desks), world_dy = -94.
Camera cy values below are written for hip 521 and shifted by C() with the hip, so framing stays relative to her.
The script placed the board at x 1100-2100 / baseline 600; the real board inner is (782,162)-(2098,578), so the charts are
re-laid inside it with the script's proportions (A left, B right, day 1 on the right of each, RTL).
  python3 make_shots.py           # writes shNN.json + geometry table
  python3 make_shots.py --check   # after rendering: frame counts + ../anim_check.png (2 frames per shot)"""
import json, math, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
MEDIA = ROOT / "media"
sys.path.insert(0, str(ROOT.parents[1] / "pipeline")); import anim

NAMES = [f"sh{i:02d}" for i in range(1, 10)]
SCRIPT_DUR = [5.0, 5.0, 6.0, 5.0, 4.5, 3.0, 5.0, 6.5, 5.0]
DUR = dict(zip(NAMES, SCRIPT_DUR))
try:
    _td = [float(x["duration"]) for x in json.loads((ROOT / "timeline.json").read_text())["scenes"]]
    if len(_td) == 9 and _td != SCRIPT_DUR: print("WARN timeline durations differ -> using timeline", _td); DUR = dict(zip(NAMES, _td))
except Exception as e: print("WARN timeline:", e)
START, _acc = {}, 0.0
for _n in NAMES: START[_n] = _acc; _acc += DUR[_n]

LAYOUT = json.loads((MEDIA / "bg/layout.json").read_text())
HIP = 556.0
WDY = HIP - 650.0
VIEWS = ("side", "q34", "front")
CH = {v: anim.Char(MEDIA / "chars/hana" / v, 1.0) for v in VIEWS}
def DES(d): return {k: -v for k, v in d.items()}            # designer (ccw+) -> engine (cw+)
RAISE = {"q34": DES(dict(arm_upper_f=-135, arm_lower_f=-25)), "front": DES(dict(arm_upper_r=140, arm_lower_r=22))}
REST = {"side": dict(arm_upper_f=-4, arm_lower_f=-10, arm_upper_b=5, arm_lower_b=-8),
        "q34": dict(arm_upper_f=7, arm_lower_f=-6, arm_upper_b=-6, arm_lower_b=5),
        "front": dict(arm_upper_l=7, arm_lower_l=-5, arm_upper_r=-7, arm_lower_r=5)}
TOP = ("x", "y", "rot", "sx", "sy", "scale")


class H:
    """hana actor builder (day05 A/B, per-view rest pose, faces, talk, view switches)"""
    def __init__(s, view, x, flip=False, scale=1.0, z=0, blur=0, **pose):
        s.view0, s.flip0, s.z, s.blur = view, flip, z, blur
        s.ch, s.osc, s.faces, s.talk, s.views = {}, [], [], [], []
        st = dict(x=x, y=650.0, rot=0.0, sx=1.0, sy=1.0, scale=scale, torso=0.0, head=0.0); st.update(REST[view]); st.update(pose)
        for c, v in st.items(): s.ch[c] = [[0.0, float(v), "io"]]
    def v(s, c): return s.ch[c][-1][1] if c in s.ch else (1.0 if c in ("sx", "sy", "scale") or c.startswith("s:") else 0.0)
    def pose(s): return {c: L[-1][1] for c, L in s.ch.items() if c not in TOP}
    def mv(s, t0, t1, ease="io", **o):
        for c, val in o.items():
            if c not in s.ch: s.ch[c] = [[0.0, s.v(c), "io"]]
            L = s.ch[c]
            if L[-1][0] < t0 - 1e-6: L.append([t0, L[-1][1], "io"])
            L.append([t1, float(val), ease])
        return s
    def wob(s, ch, amp, period, t0, t1, phase=0.0): s.osc.append(dict(ch=ch, amp=amp, period=period, t0=t0, t1=t1, phase=phase))
    def breathe(s, t0, t1): s.wob("y", 2.5, 2.4, t0, t1); s.wob("torso", 1.0, 2.4, t0, t1, 0.25)
    def face(s, t, f): s.faces.append((round(t, 4), f)); return s
    def dump(s):
        g = {}
        for c, L in s.ch.items():
            for t, v, e in L:
                kk = g.setdefault((round(t, 4), e), {"t": round(t, 4), "ease": e})
                if c in TOP: kk[c] = round(v, 4)
                else: kk.setdefault("pose", {})[c] = round(v, 3)
        keys = sorted(g.values(), key=lambda a: a["t"])
        keys += [{"t": t, "face": f} for t, f in s.faces] + [{"t": t, "view": v, "flip": fl} for t, v, fl in s.views]
        return dict(char="hana", view=s.view0, flip=s.flip0, z=s.z, blur=s.blur, keys=keys, osc=s.osc, talk=s.talk)


def gesture(a, ta, t0, t1, ant, act, over=None, sq=0.03, settle=0.2):
    """script gesture template: anticipation [ta,t0] opposite to the action + squash -> action [t0,t1] (ease out)
    -> settle: 'over' = (channel, deg) overshoot at t1, back over 'settle' s"""
    a.mv(ta, t0, "io", sx=1 + sq / 2, sy=1 - sq, **ant)
    tg = dict(act)
    if over: tg[over[0]] = act[over[0]] + over[1]
    a.mv(t0, t1, "out", sx=1.0, sy=1.0, **tg)
    if over: a.mv(t1, t1 + settle, "io", **{over[0]: act[over[0]]})
    return a


def joint(view, x, part, pose, flip=False, scale=1.0, frac=None, rot=0.0, local=None):
    ch = CH[view]; Ms = ch.world(lambda n: pose.get(n, 0.0), x, HIP, rot, flip); p = ch.parts[part]
    q = local if local is not None else p["pivot"] if frac is None else [p["pivot"][i] + frac * (p["tip"][i] - p["pivot"][i]) for i in (0, 1)]
    w = Ms[part] @ np.array([q[0], q[1], 1.0]); return x + scale * (w[0] - x), HIP + scale * (w[1] - HIP)


def aim(view, x, upper, lower, tgt, pose, flip=False, scale=1.0, bend=-6.0):
    """near-straight arm pointing at a world target: upper angle from the real shoulder and the sprite's own axis"""
    sx_, sy_ = joint(view, x, upper, pose, flip, scale); dx, dy = tgt[0] - sx_, tgt[1] - sy_
    p = CH[view].parts[upper]; off = math.degrees(math.atan2(-(p["tip"][0] - p["pivot"][0]), p["tip"][1] - p["pivot"][1]))
    ang = math.degrees(math.atan2(dx, dy)) if flip else math.degrees(math.atan2(-dx, dy))
    return {upper: round(ang - off - pose.get("torso", 0.0), 2), lower: bend}


def ik(view, x, upper, lower, tgt, pose, ur, lr, flip=False, scale=1.0):
    best = (1e9, 0.0, 0.0)
    for u in np.arange(ur[0], ur[1] + 1e-6, 2.0):
        for l in np.arange(lr[0], lr[1] + 1e-6, 2.0):
            q = joint(view, x, lower, dict(pose, **{upper: u, lower: l}), flip, scale, frac=1.0)
            c = math.hypot(q[0] - tgt[0], q[1] - tgt[1]) + 0.04 * abs(l)
            if c < best[0]: best = (c, float(u), float(l))
    return {upper: best[1], lower: best[2]}, best[0]


# ---- chart (art coords inside the real board) ----
BASE, UA, UB = 500.0, 26.0, 62.3          # px per score point / per million tokens (tallest bars 234 / 240 px)
SC, TK = [7.5, 8.5, 9.0, 8.75, 7.75], [3.85, 0.87, 0.29, 0.41, 0.47]
ACX, BCX = [1340, 1240, 1140, 1040, 940], [1980, 1880, 1780, 1680, 1580]
DIG = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
LBL = [f"اليوم {i}".translate(DIG) for i in range(1, 6)]
FULL, NO = (-2.0, -1.0), None
def top(c, i): return (ACX[i], BASE - SC[i] * UA) if c == "A" else (BCX[i], BASE - TK[i] * UB)
def CHART(a_t, b_t, dashed=None):
    def bars(cxs, vals, u, ts, cols, eases, dec):
        return [dict(cx=cxs[i], v=vals[i], h=round(vals[i] * u, 2), col=cols[i], t0=(ts[i] or (1e9, 0))[0], t1=(ts[i] or (0, 1e9 + 1))[1],
                     ease=eases[i], label=LBL[i], dec=dec[i]) for i in range(5)]
    A = dict(title="الدرجة (من ١٠)", tx=1140, ty=205, x0=885, x1=1395, axis_top=250,
             bars=bars(ACX, SC, UA, a_t, ["#7CC47F"] * 4 + ["#F26B5B"], ["back"] * 4 + ["out"], [1, 1, 1, 2, 2]))
    B = dict(title="التوكن لكل دقيقة (مليون)", tx=1780, ty=205, x0=1525, x1=2035, axis_top=250,
             bars=bars(BCX, TK, UB, b_t, ["#6FB7E9"] * 5, ["back"] * 5, [2] * 5))
    f = dict(type="chart", base=BASE, charts=[A, B], source=dict(text="المصدر: سجلات الفريق", x=1460, y=556, size=16))
    if dashed is not None: f["dashed"] = [dict(t=dashed, y=round(BASE - SC[3] * UA, 2), x0=885, x1=1395)]
    return f
ALL = [FULL] * 5


def C(t, cx, z, cy, e="io"): return dict(t=round(t, 4), x=cx - 960, y=round(cy + (HIP - 521.0) - WDY, 2), zoom=z, ease=e)
def SM(t, parts, **o): return dict(type="smear", t=t, actor=0, parts=parts, stretch=1.4, blur=12, **o)
def TXT(txt, t, y, size, out=None, reveal=None):
    d = dict(type="text", text=txt, t=t, fade_in=0.5, fade=0.5, x=960, y=y, size=size, color="#FFFFFF", stroke="#22304F", stroke_w=6)
    if out is not None: d["out"] = out
    if reveal: d.update(reveal=reveal, fade_in=0.01)
    return d

SPECS = {}
def shot(name, cam, actors, fx, props=(), **extra):
    d = dict(duration=DUR[name], size=[1280, 720], fps=30, world_dy=WDY, twos=True, layers=[["wall", 1.0], ["board", 1.0]],
             fg=[["desks", 1.0]], camera=cam, actors=[a.dump() for a in actors] + list(props), fx=fx)
    d.update(extra)
    (OUT / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1)); SPECS[name] = d


# ---- window: outside.png seen through the glass (parallax 0.3) ----
_wa = np.asarray(Image.open(MEDIA / "bg/wall.png").convert("RGBA"))
_x0, _y0, _x1, _y1 = map(int, LAYOUT["windows"][0])
if int(np.median(_wa[_y0 + 20:_y1 - 20, _x0 + 20:_x1 - 20, 3])) < 128:
    WIN_LAYERS = [["outside", 0.3], ["wall", 1.0], ["board", 1.0]]; print("wall: windows already transparent")
else:
    _arr = _wa.copy()
    for r in LAYOUT["windows"]:
        x0, y0, x1, y1 = map(int, r); sub = _arr[y0:y1, x0:x1].astype(np.int32)
        ref = np.median(sub[..., :3].reshape(-1, 3), axis=0); m = np.sqrt(((sub[..., :3] - ref) ** 2).sum(-1)) < 70
        sub[..., 3] = np.where(m, 0, sub[..., 3]); _arr[y0:y1, x0:x1] = sub.astype(np.uint8)
        print(f"wall: window {r} glass keyed {m.mean():.0%}")
    Image.fromarray(_arr, "RGBA").save(MEDIA / "bg/wall_win.png")
    WIN_LAYERS = [["outside", 0.3], ["wall_win", 1.0], ["board", 1.0]]

PROPS = MEDIA / "props"; PROPS.mkdir(exist_ok=True)
def _sweat():
    S = 8; w, h = 30 * S, 46 * S; im = Image.new("RGBA", (w, h)); d = ImageDraw.Draw(im); ln = (40, 70, 120, 255)
    d.polygon([(w / 2, 0), (0.06 * w, h - w / 2), (0.94 * w, h - w / 2)], fill=(150, 205, 255, 245))
    d.ellipse([0, h - w, w, h], fill=(150, 205, 255, 245), outline=ln, width=2 * S)
    d.line([(w / 2, 0), (0.05 * w, h - w / 2)], fill=ln, width=2 * S); d.line([(w / 2, 0), (0.95 * w, h - w / 2)], fill=ln, width=2 * S)
    d.ellipse([w * 0.28, h - w * 0.72, w * 0.48, h - w * 0.46], fill=(255, 255, 255, 255))
    im.resize((30, 46), Image.LANCZOS).save(PROPS / "sweat.png")
_sweat()
def head_local(view, face="shock"):
    al = np.asarray(Image.open(MEDIA / f"chars/hana/{view}/head_{face}.png").convert("RGBA"))[..., 3]
    ys, xs = (al > 40).nonzero(); return [float((xs.min() + xs.max()) / 2), float((ys.min() + ys.max()) / 2)], float(xs.max() - xs.min())

GEO = []
def rest_arms(view, side): return {k: v for k, v in REST[view].items() if k.endswith(side)}


def sh01():
    a = H("q34", 640); a.breathe(0, 5.0); a.face(0, "calm").face(3.2, "smile"); R = RAISE["q34"]
    gesture(a, 3.2, 3.4, 3.62, ant=dict(arm_upper_f=-8, arm_lower_f=-20, torso=2), act=dict(R, torso=0), over=("arm_upper_f", 5))
    a.wob("arm_lower_f", 20, 0.36, 3.7, 4.42)
    a.mv(4.45, 4.95, **rest_arms("q34", "_f"))
    shot("sh01", [C(0, 1300, 1.0, 540), C(5.0, 1240, 1.08, 540)], [a],
         [CHART([NO] * 5, [NO] * 5), TXT("٥ أيام من التعلّم", 0.8, 975, 86, out=4.1, reveal=[0.8, 1.6]), SM(3.5, ["arm_upper_f", "arm_lower_f"]),
          dict(type="fade_in", t=0, dur=0.4)])


def sh02():
    a = H("front", 1000); a.breathe(0, 5.0); a.face(0, "smile"); a.talk = [[0.6, 2.2], [2.8, 4.3]]; a.wob("head", 2.0, 1.7, 0.6, 4.3)
    gesture(a, 0.8, 1.0, 1.25, ant=dict(arm_upper_r=-12, arm_lower_r=115, rot=1.5), act=dict(arm_upper_r=-55, arm_lower_r=-35, rot=0), over=("arm_upper_r", -5))
    a.mv(3.4, 4.0, **rest_arms("front", "_r"))
    cam = [C(0, 1000, 1.5, 530), C(1.25, 1003, 1.5, 528), C(2.5, 997, 1.5, 532), C(3.75, 1003, 1.5, 529), C(5.0, 1000, 1.5, 530)]
    shot("sh02", cam, [a], [CHART([NO] * 5, [NO] * 5), SM(1.1, ["arm_upper_r", "arm_lower_r"])], bg_blur=6)


def sh03():
    X, Sc = 680, 1.15
    a = H("side", X, scale=Sc, blur=3); a.breathe(0, 6.0); a.face(0, "calm").face(1.0, "smile"); a.talk = [[3.8, 5.4]]
    P = lambda tg: aim("side", X, "arm_upper_f", "arm_lower_f", tg, a.pose(), scale=Sc)
    gesture(a, 0.4, 0.6, 0.8, ant=dict(arm_upper_f=20, arm_lower_f=-110), act=P((ACX[0], BASE - 20)), over=("arm_upper_f", -5))
    grow = [(1.0, 1.6), (1.7, 2.3), (2.4, 3.0), (3.1, 3.7)]
    for i, (t0, t1) in enumerate(grow): a.mv(t0, t1, **P(top("A", i)))
    a.mv(4.0, 4.6, **rest_arms("side", "_f"))
    GEO.append(("sh03 shoulder", [round(v) for v in joint("side", X, "arm_upper_f", a.pose(), scale=Sc)]))
    shot("sh03", [C(0, 1250, 1.6, 400), C(6.0, 1270, 1.6, 400)], [a], [CHART(grow + [NO], [NO] * 5), SM(0.7, ["arm_upper_f", "arm_lower_f"])])


def sh04():
    X = 1420
    a = H("side", X); a.breathe(0, 5.0); a.face(0, "calm").face(2.0, "smile"); a.talk = [[0.6, 2.0], [3.2, 4.4]]
    P = lambda tg, bend=-6.0: aim("side", X, "arm_upper_f", "arm_lower_f", tg, a.pose(), bend=bend)
    gesture(a, 0.2, 0.4, 0.6, ant=dict(arm_upper_f=20, arm_lower_f=-110), act=P((BCX[0], BASE - 20)), over=("arm_upper_f", -5))
    grow = [(0.8, 1.4), (1.5, 1.9), (2.0, 2.3), (2.4, 2.7), (2.8, 3.1)]
    for i, (t0, t1) in enumerate(grow): a.mv(t0, t1, **P(top("B", i)))
    gesture(a, 3.4, 3.6, 3.9, ant=P((1780, 360)), act=P((1780, 470), bend=0.0), over=("arm_upper_f", 5))   # palm_down
    a.mv(4.4, 4.9, **rest_arms("side", "_f"))
    shot("sh04", [C(0, 1720, 1.3, 540), C(5.0, 1740, 1.3, 540)], [a], [CHART([FULL] * 4 + [NO], grow), SM(0.5, ["arm_upper_f", "arm_lower_f"]),
                                                                      SM(3.7, ["arm_upper_f", "arm_lower_f"])])


def sh05():
    X = 720
    a = H("q34", X); a.breathe(0, 4.5); a.face(0, "smile").face(1.4, "shock")
    tap, err = ik("q34", X, "arm_upper_b", "arm_lower_b", (ACX[4], BASE - 8), a.pose(), (-130, 10), (-110, 20))
    GEO.append(("sh05 tap IK", tap, "err px", round(err, 1)))
    gesture(a, 0.1, 0.3, 0.45, ant={"arm_upper_b": tap["arm_upper_b"] + 25, "arm_lower_b": tap["arm_lower_b"] - 35}, act=tap,
            over=("arm_upper_b", -5), settle=0.15)
    shock = dict(arm_upper_f=-20, arm_lower_f=-115, arm_upper_b=15, arm_lower_b=115, rot=-12, x=X - 25, head=-4)
    gesture(a, 1.2, 1.4, 1.6, ant=dict(arm_upper_b=0, arm_lower_b=0, arm_upper_f=5, head=6), act=shock, over=("rot", -5), sq=0.04)
    a.mv(1.4, 1.5, "out", y=632); a.mv(1.5, 1.62, "in", y=650); a.wob("rot", 0.8, 0.16, 1.9, 3.2)
    hl, hw = head_local("q34"); hx, hy = joint("q34", X - 25, "head", dict(a.pose(), **{k: v for k, v in shock.items() if k not in TOP}), rot=-12, local=hl)
    dx, dy = hx + 0.42 * hw, hy - 0.22 * hw
    GEO.append(("sh05 head centre", round(hx), round(hy), "drop", round(dx), round(dy)))
    drop = dict(image="media/props/sweat.png", t0=1.55, z=5, keys=[dict(t=1.55, x=dx, y=dy - WDY, sx=0.3, sy=0.3), dict(t=1.72, x=dx, y=dy - WDY, sx=1, sy=1, ease="out"),
                                                                 dict(t=4.5, x=dx + 4, y=dy + 26 - WDY, ease="linear")])
    cam = [C(0, 900, 1.4, 450), C(1.4, 900, 1.4, 450), C(1.8, 860, 1.6, 430, "out")]
    shot("sh05", cam, [a], [CHART([FULL] * 4 + [(0.5, 1.3)], ALL, dashed=1.3), dict(type="shake", t=1.4, dur=0.2, amp=8),
                            SM(0.35, ["arm_upper_b", "arm_lower_b"]), SM(1.5, None, dir=[-1.0, 0.0])], props=[drop])


def sh06():
    cam = [dict(t=0, x=0, y=540, zoom=1.0), dict(t=3.0, x=0, y=540, zoom=1.12)]
    fx = [dict(type="flash", t=0, dur=0.067, amp=0.35), dict(type="speedlines", dir="radial", t=0, dur=1.0, n=46), dict(type="shake", t=0.1, dur=0.15, amp=6)]
    shot("sh06", cam, [], fx, bg_image="media/closeups/hana_eyes.png", world_dy=0, twos=False, fg=[])


def sh07():
    a = H("side", 920, flip=True); a.breathe(0, 5.0); a.face(0, "calm").face(3.5, "smile")
    gesture(a, 2.3, 2.5, 2.8, ant=dict(head=8, torso=3), act=dict(head=0, torso=0, **REST["q34"]), over=("head", -4))
    a.views.append((2.6, "q34", False))                      # on the twos grid = the smear frame (78)
    gesture(a, 3.9, 4.1, 4.4, ant=dict(head=-4), act=dict(head=10), sq=0.0)
    a.mv(4.4, 4.7, head=0)
    shot("sh07", [C(0, 610, 1.6, 420), C(5.0, 640, 1.6, 420, "linear")], [a],
         [CHART(ALL, ALL, dashed=-1), dict(type="leaves", clip=[LAYOUT["windows"][0]], n=12), SM(2.6, None, dir=[1.0, 0.0])], layers=WIN_LAYERS)


def sh08():
    a = H("front", 1000); a.breathe(0, 6.5); a.face(0, "smile"); a.talk = [[0.7, 1.8], [3.5, 5.1]]; a.wob("head", 2.0, 1.7, 0.7, 5.1)
    gesture(a, 2.1, 2.5, 2.8, ant=dict(arm_upper_r=5, arm_lower_r=75), act=dict(arm_upper_r=-70, arm_lower_r=-100), over=("arm_upper_r", -5), sq=0.04)
    a.mv(3.5, 4.1, **rest_arms("front", "_r"))
    gesture(a, 4.3, 4.5, 4.7, ant=dict(arm_upper_r=0, arm_lower_r=60, rot=-1.5), act={"arm_upper_r": -50, "arm_lower_r": 140, "s:arm_lower_r": 1.3, "rot": 0},
            over=("arm_upper_r", -5))
    shot("sh08", [C(0, 1000, 1.8, 480), C(6.5, 1000, 1.9, 470)], [a],
         [CHART(ALL, ALL, dashed=-1), SM(2.6, ["arm_upper_r", "arm_lower_r"]), SM(4.6, ["arm_upper_r", "arm_lower_r"])], bg_blur=6)


def sh09():
    a = H("q34", 700); a.breathe(0, 5.0); a.face(0, "smile"); a.talk = [[0.4, 1.6]]; R = RAISE["q34"]
    gesture(a, 1.8, 2.0, 2.22, ant=dict(arm_upper_f=-8, arm_lower_f=-20, torso=2), act=dict(R, torso=0), over=("arm_upper_f", 5))
    a.wob("arm_lower_f", 22, 0.45, 2.3, 3.2)
    a.mv(3.4, 3.9, **rest_arms("q34", "_f"))
    shot("sh09", [C(0, 1300, 1.25, 480), C(4.0, 1440, 1.0, 540, "out"), C(5.0, 1440, 1.0, 540)], [a],
         [CHART(ALL, ALL, dashed=-1), SM(2.1, ["arm_upper_f", "arm_lower_f"]), TXT("النهاية", 2.5, 960, 96)])


CHECK_T = {"sh01": (2.0, 3.9), "sh02": (1.1, 3.0), "sh03": (0.9, 3.4), "sh04": (1.5, 3.8), "sh05": (0.5, 2.5),
           "sh06": (0.3, 2.5), "sh07": (1.5, 3.8), "sh08": (2.9, 5.0), "sh09": (0.3, 4.0)}
def check():
    bad = 0
    for n in NAMES:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets",
                            "-of", "csv=p=0", str(MEDIA / f"{n}.mp4")], capture_output=True, text=True).stdout.strip()
        nf, want = int(r or 0), round(DUR[n] * 30); bad += nf != want; print(n, nf, want, "OK" if nf == want else "MISMATCH")
    tw, th = 520, 293; panel = Image.new("RGB", (3 * tw, 6 * (th + 24)), (20, 20, 24)); d = ImageDraw.Draw(panel); i = 0
    tmp = OUT / "_chk.png"
    for n in NAMES:
        for t in CHECK_T[n]:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(MEDIA / f"{n}.mp4"), "-frames:v", "1", str(tmp)], check=True)
            x, y = (i % 3) * tw, (i // 3) * (th + 24)
            panel.paste(Image.open(tmp).convert("RGB").resize((tw, th), Image.LANCZOS), (x, y + 24))
            d.text((x + 6, y + 5), f"{n}  t={t:.2f}  abs {START[n] + t:.2f}", fill=(235, 235, 235)); i += 1
    tmp.unlink(); panel.save(MEDIA / "anim_check.png"); print("panel", MEDIA / "anim_check.png", "| frame mismatches:", bad)


if __name__ == "__main__":
    if "--check" in sys.argv: check(); sys.exit()
    for f in (sh01, sh02, sh03, sh04, sh05, sh06, sh07, sh08, sh09): f()
    for v in VIEWS:
        leg = "leg_lower_l" if v == "front" else "leg_lower_f"
        GEO.append((v, "feet y", round(joint(v, 0, leg, REST[v], frac=1.0)[1]), "head top ~", round(HIP - 690 + 379)))
    for g in GEO: print(*g)
    print("world_dy", WDY, "| durations", [SPECS[n]["duration"] for n in NAMES], "total", sum(SPECS[n]["duration"] for n in NAMES))
