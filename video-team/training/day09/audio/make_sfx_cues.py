#!/usr/bin/env python3
"""Build sfx_cues.csv for day 9 from shots.csv.

Each shot's action / face / fx tokens map to a free sound (see sfx/SOURCES.md).
The time inside the shot comes from the note when a sentence there names the
event with "عند X ث"; otherwise a fixed fraction of the shot is used.
Faces are voiced per actor: Kaito and Hana get different reactions.
"""
import csv
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOTS = HERE.parent / "shots.csv"
OUT = HERE / "sfx_cues.csv"

# token -> (sound, gain_db, fallback fraction, note keywords used to find the time)
FX = {
    "flour_cloud": ("puff", 0, 0.35, ["flour_cloud", "سحابة", "الطحين"]),
    "splat": ("splat", 0, 0.45, ["splat", "يرتطم", "ينفجر"]),
    "smoke": ("puff", -6, 0.3, ["smoke", "دخان"]),
    "confetti": ("cheer", -2, 0.3, ["confetti", "كونفيتي"]),
    "speedlines": ("whoosh", -5, 0.3, ["speedlines", "run", "يركض"]),
    "sparkle": ("sparkle", -12, 0.6, ["sparkle", "تلمع"]),
}
ACTION = {
    "jump": ("boing", -3, 0.4, ["jump"]),
    "fall": ("fall", 0, 0.5, ["fall", "impact", "يسقط"]),
    "slip": ("fall", 0, 0.5, ["slip", "impact", "ينزلق"]),
    "run": ("run_halt", -4, 0.1, ["run", "يركض"]),
    "recoil": ("boing", -6, 0.4, ["recoil", "يرتد"]),
    "stir:bowl": ("splat", -10, 0.5, ["stir"]),
}
# face -> per actor sound
FACE = {
    "wide_shock": {"kaito": ("yelp", -3), "hana": ("gasp", 0)},
    "shock": {"kaito": ("yelp", -3), "hana": ("gasp", 0)},
    "angry": {"kaito": ("groan", 0), "hana": ("groan", -4)},
    "cry": {"kaito": ("groan", -2), "hana": ("groan", -6)},
    "embarrassed": {"kaito": ("groan", -6), "hana": ("giggle", -2)},
    "big_laugh": {"kaito": ("laugh", -4), "hana": ("laugh", -4)},
    "laugh": {"kaito": ("giggle", -4), "hana": ("giggle", -2)},
}
NOTE_WORDS = [  # sounds named only in the note
    ("knock", -2, ["يطرق", "طرق", "طرقة"]),
    ("timer", -4, ["المؤقت", "مؤقت", "timer"]),
    ("mixer", -8, ["mixer", "الخلاط", "الخلّاط"]),
    ("fail", -3, ["فشل"]),
    ("sparkle", -8, ["فكرة", "idea"]),
]
TIME = re.compile(r"عند\s*(\d+(?:\.\d+)?)\s*ث")


def note_time(note, words, dur):
    for sent in re.split(r"[.؛\n]", note):
        if any(w in sent for w in words):
            m = TIME.search(sent)
            if m and float(m.group(1)) < dur:
                return float(m.group(1))
    return None


def main():
    rows = list(csv.DictReader(open(SHOTS, newline="")))
    cues, t0 = [], 0.0
    prev_cry, oven_done = False, False
    for r in rows:
        dur = float(r["dur"])
        note = r["note"]
        local = []

        def add(sound, gain, frac, words):
            t = note_time(note, words, dur)
            local.append((t if t is not None else frac * dur, sound, gain))

        for tok in r["fx"].split("+"):
            if tok in FX:
                add(*FX[tok])
        acts = r["action"].split("|")
        for a in acts:
            for tok in a.split("+"):
                if tok in ACTION:
                    add(*ACTION[tok])
        actors = [a.split("@")[0] for a in r["actors"].split("|") if a]
        for i, face in enumerate(r["face"].split("|")):
            if face in FACE and i < len(actors):
                snd, g = FACE[face][actors[i]]
                add(snd, g, 0.35 + 0.1 * i, [face])
        for snd, g, words in NOTE_WORDS:
            if any(w in note for w in words):
                add(snd, g, 0.5, words)
        # each failure lands on a cry: a sad horn on the first shot of a cry run
        cry = "cry" in r["face"]
        if cry and not prev_cry:
            add("fail", -3, 0.3, ["cry", "tears"])
        prev_cry = cry
        if r["plate"] == "oven" and not oven_done:
            add("timer", -4, 0.15, ["timer"])
            oven_done = True
        # one cue per sound per shot, and at least 0.3 s between cues in a shot
        local.sort()
        seen, last = set(), -9.0
        for t, snd, g in local:
            if snd in seen or t - last < 0.3:
                continue
            seen.add(snd)
            last = t
            cues.append((round(t0 + t, 2), snd, g))
        t0 += dur
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "sfx", "gain_db"])
        w.writerows(sorted(cues))
    print(f"{len(cues)} cues over {t0:.1f}s -> {OUT.name}")


if __name__ == "__main__":
    main()
