#!/usr/bin/env python3
"""Build sfx_cues.csv for day 10 ("Pip").

Two sources:
1. timeline.json: the writer put every sound event in each scene's "sfx" list
   with an absolute time ("abs") and an Arabic label. Labels map to files below.
2. shots.csv: human faces get a short non-verbal voice (gasp, yelp, laugh...),
   timed from the note's "عند X ث" when it names the face, else a fixed fraction.
"""
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY = HERE.parent
OUT = HERE / "sfx_cues.csv"

# first matching keyword wins: (keyword in label, sound, gain_db)
LABELS = [
    ("بعيد", None, -9),          # modifier: handled below, lowers the matched sound
    ("صفير بيب ناعم", "beep_love", -3),
    ("صفير بيب ضعيف", "beep_worried", -6),
    ("صفير بيب منخفض", "beep_worried", -4),
    ("صفير بيب متقطع", "beep_error", -2),
    ("صفير بيب نشاز", "beep_error", -2),
    ("صفير بيب", "beep_happy", -2),
    ("صفير تشغيل", "power_up", -8),
    ("صفير تحذير", "alarm", -8),
    ("تنبيه جهاز", "beep_worried", -8),
    ("إنذار", "alarm", -5),
    ("ارتطام نيزك", "impact", 0),
    ("وشيش", "meteor_fly", -2),
    ("هبوط الطاقة", "power_down", -2),
    ("طنين ينطفئ", "power_down", -4),
    ("عودة الطاقة", "power_up", -1),
    ("شرر", "sparks", -6),
    ("هسهسة غرفة الضغط", "airlock", -3),
    ("هبوط مكتوم", "impact", -16),   # low-gravity landing: a soft thud
    ("دفعة", "whoosh", -4),
    ("ارتطام معدني", "knock", -2),
    ("طرق معدني", "knock", -2),
    ("ارتطام", "knock", -2),
    ("خشخشة أدوات", "knock", -10),
    ("طق", "click", -6),              # طقطقة، طقة قفل، طقة لاصق
    ("نقرات أزرار", "click", -6),
    ("رنين", "sparkle", -8),
    ("طنين زجاج", "sparkle", -10),
    ("طنين تحويم", "servo", -8),
    ("احتكاك عجلة", "servo", -6),
    ("خطوات", "run_halt", -8),
    ("رشة ماء", "splat", -4),
    ("صفعة", "splat", -6),
    ("نبض خافت", "hum", -8),
]
FACE = {  # human faces only; Pip speaks through the labelled beeps
    "wide_shock": {"kaito": ("yelp", -3), "hana": ("gasp", 0)},
    "shock": {"kaito": ("yelp", -5), "hana": ("gasp", -2)},
    "worried": {"kaito": ("groan", -8)},  # a gasp on every worried look was too much
    "angry": {"kaito": ("groan", 0), "hana": ("groan", -4)},
    "cry": {"kaito": ("groan", -2), "hana": ("groan", -6)},
    "embarrassed": {"kaito": ("groan", -6), "hana": ("giggle", -2)},
    "big_laugh": {"kaito": ("laugh", -4), "hana": ("laugh", -4)},
    "laugh": {"kaito": ("giggle", -4), "hana": ("giggle", -2)},
}
TIME = re.compile(r"عند\s*(\d+(?:\.\d+)?)\s*ث")


def label_sound(label):
    far = "بعيد" in label
    for key, snd, g in LABELS[1:]:
        if key in label:
            return snd, g + (-9 if far else 0)
    return None, 0


def note_time(note, word, dur):
    for sent in re.split(r"[.؛\n]", note):
        if word in sent:
            m = TIME.search(sent)
            if m and float(m.group(1)) < dur:
                return float(m.group(1))
    return None


def main():
    tl = json.load(open(DAY / "timeline.json"))
    scenes = tl.get("scenes", tl.get("shots", []))
    cues, unmapped = [], set()
    for s in scenes:
        for e in s.get("sfx", []):
            snd, g = label_sound(e["label"])
            if snd:
                cues.append((float(e["abs"]), snd, g))
            else:
                unmapped.add(e["label"])
    t0 = 0.0
    for r in csv.DictReader(open(DAY / "shots.csv", newline="")):
        dur = float(r["dur"])
        actors = [a.split("@")[0] for a in r["actors"].split("|") if a]
        for i, face in enumerate(r["face"].split("|")):
            if face in FACE and i < len(actors) and actors[i] in FACE[face]:
                snd, g = FACE[face][actors[i]]
                t = note_time(r["note"], face, dur)
                cues.append((t0 + (t if t is not None else (0.35 + 0.1 * i) * dur), snd, g))
        t0 += dur
    # drop a cue that lands within 0.25 s of another of the same sound
    cues.sort()
    kept, last = [], {}
    for t, snd, g in cues:
        if t - last.get(snd, -9) >= 0.25:
            kept.append((round(t, 2), snd, g))
            last[snd] = t
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "sfx", "gain_db"])
        w.writerows(kept)
    print(f"{len(kept)} cues over {t0:.1f}s -> {OUT.name}; unmapped labels: {sorted(unmapped) or 'none'}")


if __name__ == "__main__":
    main()
