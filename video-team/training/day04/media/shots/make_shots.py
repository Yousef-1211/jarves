#!/usr/bin/env python3
"""Choreography of day04 'مبارزة الغروب' -> sh01..sh08.json (spec: ../../script.md). Render: pipeline/anim.py.
Actor 0 = akai, actor 1 = aoi (flip). Every strike = anticipation (wind-up) -> fast 'in' ease -> follow-through 'out'."""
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


import math
import numpy as np
from PIL import Image
_r = json.loads((OUT.parent / "chars/aoi/rig.json").read_text())["parts"]["sword"]
_a = np.asarray(Image.open(OUT.parent / "chars/aoi" / _r["file"]).convert("RGBA"))[:, :, 3]
_ys, _xs = (_a > 40).nonzero(); _px, _py = _r["pivot"]; _i = ((_xs - _px) ** 2 + (_ys - _py) ** 2).argmax()
_tx, _ty = float(_xs[_i]), float(_ys[_i]); L = math.hypot(_tx - _px, _ty - _py)
TIP = (2150, 853)   # blade tip buried in the grass (script y; +world_dy 132 -> ~985)
REST = dict(x=round(TIP[0] - L / 2 * math.cos(math.radians(70)), 1), y=round(TIP[1] - L / 2 * math.sin(math.radians(70)), 1),
            rot=round(70 - math.degrees(math.atan2(_ty - _py, _tx - _px)), 1))   # blade 20 deg off vertical, down-forward


def sword_prop(keys, t0=0.0):
    return dict(prop_part=["aoi", "sword"], origin="center", z=1, t0=t0, keys=keys)


def shot(name, dur, cam, actors, fx, props=()):
    d = dict(duration=dur, size=[1280, 720], fps=30, world_dy=132, camera=cam, actors=[a.dump() for a in actors] + list(props), fx=fx)
    (OUT / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))


# sh01 - wide face-off + title
ak = A("akai", 900); ao = A("aoi", 1980, flip=True, head=6)
ak.breathe(0, 6, period=2.0, tor=2); ak.wob("head", 3, 2.0, 0, 6, 0.4)
ao.breathe(0, 6, period=2.0, phase=0.5, tor=2); ao.wob("head", 3, 2.0, 0, 6, 0.9)
shot("sh01", 6.0, [C(0, 960), C(6, 1440, e="linear")], [ak, ao], [
    dict(type="fade_in", t=0, dur=0.8),
    dict(type="text", text="مبارزة الغروب", t=0.6, fade=0.5, out=3.6, x=960, y=300, size=110,
         color="#FFF3D6", stroke="#2B1A12", stroke_w=8)])

# sh02 - close-ups: hand to hilt, whip pan, hat lifts
ak = A("akai", 900); ao = A("aoi", 1980, flip=True, head=12)
ak.breathe(0, 5.5); ao.breathe(0, 5.5, phase=0.5)
ak.mv(0.6, 0.8, arm_upper_f=14, arm_lower_f=-8, ease="out")            # anticipation: hand dips
ak.mv(0.8, 1.6, arms="HILT")
ak.mv(1.6, 2.0, head=-5, torso=3, ease="out")
ao.mv(3.2, 3.4, head=15, ease="out")                                   # anticipation: chin down
ao.mv(3.4, 4.3, head=-8); ao.mv(4.3, 4.6, head=-6, ease="out")          # overshoot + settle
ao.mv(4.4, 5.0, arms="HILT")
shot("sh02", 5.5, [C(0, 900, 1.8, 420), C(2.8, 900, 1.9, 420, "linear"), C(3.2, 1980, 1.9, 420),
                   C(5.5, 1980, 1.95, 420, "linear")], [ak, ao],
     [dict(type="speedlines", t=2.8, dur=0.4, dir="h")])

# sh03 - draw, charge, first clash t4.8
ak = A("akai", 900, "HILT"); ao = A("aoi", 1980, "HILT", flip=True, head=-6)
for a, ph in ((ak, 0.0), (ao, 0.5)):
    a.mv(0.15, 0.3, torso=-4, arm_lower_f=-112, ease="out")              # anticipation
    a.mv(0.3, 1.0, "GUARD", ease="out")
    a.wob("y", 6, 1.0, 1.0, 2.0, ph)
    a.mv(1.85, 2.0, dy=12, ease="out")                                    # crouch before the charge
    a.run(2.1, 4.3)
    a.mv(4.3, 4.6, **pose("GUARD", LEGS))
for a, x1 in ((ak, 1340), (ao, 1540)):
    x0 = a.v("x"); d = x1 - x0
    a.mv(2.0, 2.4, x=x0 + 0.1 * d, ease="in"); a.mv(2.4, 4.3, x=x0 + 0.85 * d, ease="linear"); a.mv(4.3, 4.8, x=x1, ease="out")
ak.mv(4.0, 4.45, arms="OVERHEAD", arm_upper_f=-175, torso=-6, ease="out")
ak.mv(4.45, 4.8, arm_upper_f=-118, arm_lower_f=-10, arm_upper_b=-110, arm_lower_b=-20, torso=10, ease="in")
ak.mv(4.8, 5.05, arms="CUT_END", torso=15, ease="out")                 # follow-through (deflected)
ak.mv(5.05, 5.8, "GUARD"); ak.mv(4.8, 5.4, dx=-60, ease="out")
ao.mv(4.3, 4.7, arms="BLOCK_HIGH", torso=-3, ease="out")
ao.mv(4.8, 5.0, arm_upper_f=-118, torso=-8, ease="out"); ao.mv(5.0, 5.8, "GUARD"); ao.mv(4.8, 5.4, dx=60, ease="out")
ak.breathe(5.8, 6.0); ao.breathe(5.8, 6.0)
shot("sh03", 6.0, [C(0, 1440), C(4.8, 1440), C(6.0, 1440, 1.15, 500)], [ak, ao], [
    dict(type="spark", t=1.0, n=4, size=0.5, at=[[0, "sword", 0.97]]),
    dict(type="spark", t=1.0, n=4, size=0.5, at=[[1, "sword", 0.97]]),
    dict(type="speedlines", t=3.0, dur=1.6),
    dict(type="flash", t=4.8, dur=0.12), dict(type="spark", t=4.8, n=24, at=AT),
    dict(type="shake", t=4.8, dur=0.35, amp=14)])

# sh04 - exchange of four strikes
ak = A("akai", 1300, "GUARD"); ao = A("aoi", 1580, "GUARD", flip=True)
ak.breathe(0, 7, period=1.2); ao.breathe(0, 7, period=1.2, phase=0.5)
ao.mv(0.0, 0.2, arm_upper_f=-40, sword=-70, torso=6, ease="out")        # (a) wind-up
ao.mv(0.2, 0.7, arm_upper_f=-100, sword=10, torso=-10, ease="in")
ao.mv(0.7, 0.95, arm_upper_f=-95, sword=-5, ease="out"); ao.mv(0.95, 1.4, "GUARD")
ak.mv(0.15, 0.5, arms="BLOCK_SIDE", ease="out")
ak.mv(0.7, 0.9, dx=-40, torso=-8, ease="out"); ak.mv(0.9, 1.2, torso=5)
ak.mv(1.2, 1.6, arms="OVERHEAD", arm_upper_f=-172, torso=-6, ease="out")  # (b)
ak.mv(1.6, 2.2, arm_upper_f=-95, arm_lower_f=0, sword=0, arm_upper_b=-60, arm_lower_b=0, torso=12, ease="in")
ak.mv(2.2, 2.45, arm_upper_f=-75, torso=15, ease="out"); ak.mv(2.45, 2.9, "GUARD")
ao.mv(1.6, 2.0, arms="BLOCK_SIDE", sword=-30, ease="out"); ao.mv(2.2, 2.4, dx=20, torso=-6, ease="out")
ao.mv(2.4, 2.9, "GUARD")
ak.mv(2.75, 3.0, torso=-8, arm_upper_f=-40, arm_lower_f=-60, ease="out")  # (c) thrust
ak.mv(3.0, 3.35, arm_upper_f=-90, arm_lower_f=0, sword=80, torso=14, ease="in"); ak.mv(3.0, 3.35, dx=120, ease="out")
ak.mv(3.35, 3.6, torso=10); ak.mv(3.6, 4.0, "GUARD"); ak.mv(3.6, 4.0, dx=-60)
ao.mv(3.05, 3.4, torso=-20, dx=60, ease="out"); ao.mv(3.6, 3.9, torso=5, dx=-40)
ao.mv(3.9, 4.2, arms="LOW", arm_upper_f=-10, torso=8, dy=10, ease="out")  # (d) rising cut
ao.mv(4.2, 4.8, arm_upper_f=-150, arm_lower_f=-30, sword=10, torso=-8, dx=-60, dy=-10, ease="in")
ao.mv(4.8, 5.1, arm_upper_f=-160, ease="out"); ao.mv(5.1, 5.6, "GUARD")
ak.mv(4.05, 4.2, dy=20, torso=-4, ease="out")                           # crouch, jump back
ak.mv(4.2, 4.5, y=570, leg_upper_f=-50, leg_lower_f=70, leg_upper_b=-20, leg_lower_b=60, torso=-10, ease="out")
ak.mv(4.2, 4.8, dx=-180)
ak.mv(4.5, 4.8, y=672, ease="in", **pose("GUARD", LEGS)); ak.mv(4.8, 5.1, y=650, torso=5, ease="out")
ak.mv(5.1, 5.5, x=1240, ease="io"); ak.mv(5.5, 7.0, dx=30)              # (e)
ao.mv(5.1, 5.5, x=1640); ao.mv(5.5, 7.0, dx=30)
shot("sh04", 7.0, [dict(C(0, 1440, 1.3), y=560), dict(C(0.7, 1520, 1.3), y=560), dict(C(1.5, 1440, 1.3), y=560),
                   dict(C(2.2, 1360, 1.3), y=560), dict(C(3.4, 1380, 1.3), y=560), dict(C(4.0, 1440, 1.3), y=560),
                   dict(C(4.8, 1500, 1.3), y=560), dict(C(5.2, 1460, 1.3), y=560), dict(C(7.0, 1460, 1.2), y=560)],
     [ak, ao], [dict(type="spark", t=0.7, n=12, at=AT), dict(type="shake", t=0.7, dur=0.15, amp=6),
                dict(type="spark", t=2.2, n=16, at=AT), dict(type="flash", t=2.2, dur=0.08),
                dict(type="speedlines", t=3.2, dur=0.3)])

# sh05 - blade lock, struggle, separation
ak = A("akai", 1240, "GUARD"); ao = A("aoi", 1640, "GUARD", flip=True)
for a, x1 in ((ak, 1330), (ao, 1550)):
    a.mv(0, 0.15, dy=10, torso=-3, ease="out")
    a.mv(0.15, 0.8, x=x1, y=650, arms="BLOCK_SIDE", torso=15, ease="in")
    a.wob("arm_upper_f", 2.5, 0.16, 1.0, 4.2); a.wob("torso", 2, 0.5, 1.0, 4.2)
    a.mv(1.0, 2.0, dx=30); a.mv(2.0, 3.2, dx=-50); a.mv(3.2, 4.2, dx=20)
ak.mv(1.0, 2.0, torso=19); ak.mv(2.0, 3.2, torso=9); ak.mv(3.2, 4.2, torso=16)
ao.mv(1.0, 2.0, torso=9); ao.mv(2.0, 3.2, torso=20); ao.mv(3.2, 4.2, torso=13)
ak.mv(4.2, 4.7, "GUARD", dx=-220, ease="out"); ao.mv(4.2, 4.7, "GUARD", dx=220, ease="out")
ak.breathe(4.7, 6.5, period=1.2); ao.breathe(4.7, 6.5, period=1.2, phase=0.5)
ak.mv(5.3, 5.5, dy=8, torso=8, ease="out"); ak.mv(5.5, 6.2, arms="OVERHEAD", y=650, torso=-4)
ao.mv(5.2, 6.0, arms="LOW", torso=8, dy=15)
fx5 = [dict(type="flash", t=0.8, dur=0.1), dict(type="spark", t=0.8, n=30, at=AT), dict(type="shake", t=0.8, dur=0.25, amp=10),
       dict(type="shake", t=1.0, dur=3.2, amp=3, decay=False), dict(type="flash", t=4.2, dur=0.08)]
fx5 += [dict(type="spark", t=round(1.2 + 0.4 * i, 2), n=6, size=0.6, core=False, at=AT) for i in range(8)]
shot("sh05", 6.5, [C(0, 1440), C(0.8, 1440), C(1.0, 1440, 1.9, 470, "out"), C(4.2, 1440, 1.9, 470),
                   C(4.8, 1440, 1.1, 540), C(6.5, 1440, 1.1, 540)], [ak, ao], fx5)

# sh06 - decisive slow-motion cut, Aoi's sword flies and sticks in the ground
ak = A("akai", 1160, "GUARD", torso=-4, **pose("OVERHEAD", ARMS)); ao = A("aoi", 1720, "GUARD", flip=True, **pose("LOW", ARMS))
for a, x1 in ((ak, 1290), (ao, 1600)):
    a.run(0.05, 1.1); a.mv(0.0, 1.2, x=x1, ease="linear"); a.mv(1.1, 1.3, **pose("GUARD", LEGS))
ak.mv(1.2, 1.8, arm_upper_f=-178, torso=-6, ease="out")                 # slow wind-up
ak.mv(1.8, 2.4, arm_upper_f=-115, arm_lower_f=-10, arm_upper_b=-110, arm_lower_b=-20, torso=8, ease="in")
ak.mv(2.4, 3.6, arms="CUT_END", torso=15, ease="out"); ak.mv(1.8, 3.6, dx=60)
ak.mv(3.6, 4.4, arm_upper_f=-88, arm_lower_f=-8, sword=85, arm_upper_b=0, arm_lower_b=0, torso=6); ak.mv(3.6, 4.4, dx=20)
ao.mv(1.2, 1.6, arm_upper_f=-8, torso=10, dy=12, ease="out")
ao.mv(1.6, 2.4, arm_upper_f=-115, arm_lower_f=-25, sword=0, torso=-4, dy=-12, ease="in")
ao.mv(2.4, 3.4, arm_upper_f=-40, arm_lower_f=-20, arm_upper_b=-20, arm_lower_b=-10, torso=-15, head=-8, ease="out")
ao.mv(2.4, 3.6, dx=50, ease="out"); ao.mv(3.6, 4.4, head=-12, torso=-12)
ao.hide.append((2.4, ["sword"]))
ak.breathe(4.4, 7.0); ao.breathe(4.4, 7.0, amp=4, period=1.4, phase=0.5)
pk, t = [], 2.4
while t < 4.6 - 1e-6:
    if t <= 3.4: p = (t - 2.4) / 1.0; x, y = 1460 + 240 * p, 500 - 380 * (1 - (1 - p) ** 2)
    else: p = (t - 3.4) / 1.2; x, y = 1700 + (REST["x"] - 1700) * p, 120 + (REST["y"] - 120) * p * p
    pk.append(dict(t=round(t, 3), x=round(x, 1), y=round(y, 1), rot=round(REST["rot"] - 540 + 540 * (t - 2.4) / 2.2, 1), ease="linear"))
    t += 0.05
pk.append(dict(t=4.6, ease="linear", **REST))
for tt, r in ((4.7, 7), (4.82, -4), (4.95, 3), (5.1, 0)): pk.append(dict(t=tt, x=REST["x"], y=REST["y"], rot=REST["rot"] + r, ease="out"))
shot("sh06", 7.0, [C(0, 1440, 1.1), C(1.2, 1440, 1.1), C(4.4, 1440, 1.5, 500), C(7.0, 1640, 1.2, 540)], [ak, ao], [
    dict(type="speedlines", t=0.6, dur=0.6), dict(type="slowmo", t=1.2, dur=3.2),
    dict(type="flash", t=2.4, dur=0.25), dict(type="spark", t=2.4, n=40, speed=0.35, at=AT),
    dict(type="shake", t=2.4, dur=0.4, amp=8), dict(type="shake", t=4.6, dur=0.1, amp=4),
    dict(type="spark", t=4.6, n=10, x=2150, y=845, color="#8A6A4A", up=True, size=0.8, core=False)],
     [sword_prop(pk, t0=2.4)])

# sh07 - Aoi kneels, Akai sheathes and offers his hand
ak = A("akai", 1370, "GUARD", arm_upper_f=-88, arm_lower_f=-8, sword=85, arm_upper_b=0, arm_lower_b=0, torso=6)
ao = A("aoi", 1650, "GUARD", flip=True, arm_upper_f=-40, arm_lower_f=-20, arm_upper_b=-20, arm_lower_b=-10, torso=-12, head=-12)
ao.hide.append((0, ["sword"]))
ak.breathe(0, 5.0); ao.breathe(0, 0.4, amp=4, period=1.2)
ao.mv(0.3, 0.5, torso=-16, dy=-6, ease="out")
ao.mv(0.5, 1.3, "KNEEL", y=790, torso=10, arm_upper_f=-15, arm_lower_f=-30, arm_upper_b=-10, arm_lower_b=-20)
ao.mv(1.3, 1.5, y=795, ease="out"); ao.breathe(1.5, 5.0, amp=2.5, period=2.2)
ak.mv(1.8, 2.6, arm_upper_f=10, arm_lower_f=-20, torso=2)
ak.mv(2.6, 3.1, arms="HILT"); ak.mv(3.1, 3.4, arms="STAND", ease="out")
ak.mv(3.6, 4.4, arm_upper_b=-70, arm_lower_b=-10, torso=8); ak.mv(3.6, 4.4, dx=20)
shot("sh07", 5.0, [C(0, 1500, 1.3, 560), C(5.0, 1500, 1.45, 580, "linear")], [ak, ao], [], [sword_prop([dict(t=0, **REST)])])

# sh08 - he rises, mutual bow, the end
ak = A("akai", 1390, "STAND", arm_upper_b=-70, arm_lower_b=-10, torso=8)
ao = A("aoi", 1650, "KNEEL", flip=True, y=795, torso=10, arm_upper_f=-15, arm_lower_f=-30, arm_upper_b=-10, arm_lower_b=-20)
ao.hide.append((0, ["sword"]))
ao.mv(0.0, 0.3, head=20, ease="out"); ao.mv(0.2, 0.6, arm_upper_f=-70, arm_lower_f=-10)
ao.mv(0.6, 1.2, y=650, leg_upper_f=0, leg_lower_f=0, leg_upper_b=0, leg_lower_b=0, head=0, torso=0)
ak.mv(0.6, 1.2, torso=-4)
ak.mv(1.4, 2.0, dx=-140, arm_upper_b=0, arm_lower_b=0, torso=0)
ao.mv(1.4, 2.0, dx=140, arms="STAND", sword=0)
for a in (ak, ao):
    a.wob("leg_upper_f", 14, 0.6, 1.4, 2.0); a.wob("leg_upper_b", 14, 0.6, 1.4, 2.0, 0.5)
    a.mv(2.0, 3.0, torso=25, head=10, arm_upper_f=0, arm_lower_f=0)
    a.mv(3.8, 4.6, torso=0, head=0, arm_upper_f=10, arm_lower_f=-20)
    a.breathe(4.6, 7.0)
shot("sh08", 7.0, [C(0, 1500, 1.45, 580), C(7.0, 1440, 1.0, 540)], [ak, ao], [
    dict(type="text", text="النهاية", t=4.8, fade=0.5, x=960, y=250, size=90, color="#FFF3D6", stroke="#2B1A12", stroke_w=7),
    dict(type="fade_out", t=6.4, dur=0.6)], [sword_prop([dict(t=0, **REST)])])
print("wrote", sorted(p.name for p in OUT.glob("sh0*.json")))
