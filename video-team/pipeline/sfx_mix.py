#!/usr/bin/env python3
"""Lay sound effects over a finished video's audio at timed cues.

cues.csv columns: t (seconds), sfx (file name in the sfx dir, no .wav), gain_db (optional)
The video stream is copied; the audio is music + cues, normalised to -14 LUFS.

usage: sfx_mix.py VIDEO CUES.csv SFX_DIR OUT.mp4
"""
import csv
import json
import subprocess
import sys
from pathlib import Path


def main():
    video, cues_csv, sfx_dir, out = sys.argv[1:5]
    sfx_dir = Path(sfx_dir)
    cues = []
    with open(cues_csv, newline="") as f:
        for row in csv.DictReader(f):
            p = sfx_dir / f"{row['sfx'].strip()}.wav"
            if not p.exists():
                print(f"skip: missing {p.name}", file=sys.stderr)
                continue
            cues.append((float(row["t"]), p, float(row.get("gain_db") or 0)))
    if not cues:
        sys.exit("no cues")
    files = sorted({c[1] for c in cues})
    idx = {p: i + 1 for i, p in enumerate(files)}
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", video]
    for p in files:
        cmd += ["-i", str(p)]
    # each file may be used many times: split it, then delay each copy
    graph, labels = [], []
    uses = {}
    for t, p, g in cues:
        uses.setdefault(p, []).append((t, g))
    n = 0
    for p, lst in uses.items():
        i = idx[p]
        outs = "".join(f"[s{i}_{k}]" for k in range(len(lst)))
        graph.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit={len(lst)}{outs}" if len(lst) > 1
                     else f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo[s{i}_0]")
        for k, (t, g) in enumerate(lst):
            ms = int(round(t * 1000))
            graph.append(f"[s{i}_{k}]volume={g}dB,adelay={ms}|{ms}[c{n}]")
            labels.append(f"[c{n}]")
            n += 1
    graph.append(f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=-16dB[m]")  # music bed sits under the cues
    mix = f"[m]{''.join(labels)}amix=inputs={n + 1}:duration=first:normalize=0"
    # pass 1: measure. Dynamic loudnorm squashes short hits back into the music,
    # so pass 2 applies one linear gain with the measured values.
    probe = cmd + ["-filter_complex", ";".join(graph + [mix + ",loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json[a]"]),
                   "-map", "[a]", "-f", "null", "-"]
    probe[probe.index("-v") + 1] = "info"
    err = subprocess.run(probe, capture_output=True, text=True, check=True).stderr
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
          f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}")
    cmd += ["-filter_complex", ";".join(graph + [mix + f",{ln},aresample=48000[a]"]), "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", out]
    subprocess.run(cmd, check=True)
    print(f"mixed {n} cues from {len(files)} sounds -> {out}")


if __name__ == "__main__":
    main()
