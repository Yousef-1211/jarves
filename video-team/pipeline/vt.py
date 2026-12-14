#!/usr/bin/env python3
"""vt.py - Video Team production pipeline.

Subcommands:
  new       <name>                       create a project from the template
  estimate  <project>                    word count + estimated narration length
  cards     <project>                    render only the text cards (PNG) for review
  render    <project> [--draft|--profile hd|4k] [--jobs N]
                                         build the final MP4 (+ SRT + chapters)
  qa        <video> [--target SECONDS]   technical QA report (Markdown)

A project is a folder with timeline.json (see projects/_template).
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
# Arabic narration pace: ~130-140 words per minute => ~2.25 words/second
WORDS_PER_SEC = {"ar": 2.25, "en": 2.5}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


# ----------------------------------------------------------------- helpers
GRADES = {
    "none": "",
    # night anime: blue-leaning shadows, slightly higher contrast, light saturation boost
    "night_anime": "colorbalance=rs=-0.06:gs=-0.02:bs=0.10:rm=-0.02:bm=0.04,"
                   "eq=contrast=1.08:saturation=1.08",
}


def run(cmd, quiet=True):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        sys.stderr.write("\n".join(res.stderr.splitlines()[-25:]) + "\n")
        raise SystemExit(f"command failed: {' '.join(map(str, cmd[:6]))} ...")
    return res


def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", str(path)]).stdout.strip()
    return float(out)


def is_rtl(text):
    return bool(ARABIC_RE.search(text or ""))


def font(style, size):
    name = {"title": "Tajawal-ExtraBold.ttf", "body": "Tajawal-Regular.ttf",
            "caption": "Tajawal-Bold.ttf"}[style]
    path = FONTS / name
    if not path.exists():
        path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    engine = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
    return ImageFont.truetype(str(path), size, layout_engine=engine)


def text_kwargs(text):
    if features.check("raqm") and is_rtl(text):
        return {"direction": "rtl", "language": "ar"}
    return {}


def wrap(text, fnt, max_w):
    lines = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for w in words:
            trial = (cur + " " + w).strip()
            if fnt.getlength(trial, **text_kwargs(trial)) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def draw_lines(draw, lines, fnt, cx, top, fill, line_gap=1.35, stroke=0):
    y = top
    h = int(fnt.size * line_gap)
    for ln in lines:
        draw.text((cx, y), ln, font=fnt, fill=fill, anchor="ma",
                  stroke_width=stroke, stroke_fill=(0, 0, 0, 255), **text_kwargs(ln))
        y += h
    return y


def hex_rgba(h, a=255):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (a,)


def panel_fill(style, alpha):
    """style.panel_color "#RRGGBB" (given alpha) or "#RRGGBBAA"; default black."""
    pc = str((style or {}).get("panel_color", "")).lstrip("#")
    if len(pc) in (6, 8):
        return tuple(int(pc[i:i + 2], 16) for i in (0, 2, 4)) + (int(pc[6:8], 16) if len(pc) == 8 else alpha,)
    return (0, 0, 0, alpha)


# ----------------------------------------------------------- text overlays
def make_card(scene, W, H, style, out, captions=False):
    """Transparent PNG with the scene title/body in the chosen layout."""
    title, body = scene.get("title", ""), scene.get("text", "")
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not title and not body:
        img.save(out)
        return out
    d = ImageDraw.Draw(img)
    layout = scene.get("layout", "center")
    accent = hex_rgba(style.get("accent", "#F2A900"))
    fg = hex_rgba(style.get("text_color", "#FFFFFF"))
    s = H / 1080
    ft, fb = font("title", int(style.get("title_size", 72) * s)), font("body", int(style.get("body_size", 44) * s))
    max_w = int(W * (0.8 if layout != "lower" else 0.86))
    tl, bl = (wrap(title, ft, max_w) if title else []), (wrap(body, fb, max_w) if body else [])
    block_h = len(tl) * ft.size * 1.35 + (30 * s if tl and bl else 0) + len(bl) * fb.size * 1.45

    if layout == "lower":
        pad = int(40 * s)
        # keep the panel above the burned-in caption zone
        top = H - int(block_h) - int((300 if captions else 150) * s)
        # style.panel_color: "#RRGGBB" (alpha 170) or "#RRGGBBAA"; default black/170
        fill = panel_fill(style, 170)
        x0, x1 = int(W * 0.05), int(W * 0.95)
        if style.get("panel_fit"):  # panel hugs the widest line (+ margin), centered
            widest = max([ft.getlength(l, **text_kwargs(l)) for l in tl] +
                         [fb.getlength(l, **text_kwargs(l)) for l in bl])
            half = min(int(widest / 2) + int(60 * s), W // 2 - int(W * 0.05))
            x0, x1 = W // 2 - half, W // 2 + half
        d.rounded_rectangle([x0, top - pad, x1, top + int(block_h) + pad], radius=int(24 * s), fill=fill)
        d.rectangle([x1 - int(10 * s), top - pad, x1, top + int(block_h) + pad], fill=accent)
    else:  # center / title
        top = (H - int(block_h)) // 2
        if layout == "center" and style.get("panel", True):
            pad = int(50 * s)
            d.rounded_rectangle([int(W * 0.07), top - pad, int(W * 0.93), top + int(block_h) + pad],
                                radius=int(28 * s), fill=(0, 0, 0, 140))
    y = draw_lines(d, tl, ft, W // 2, top, accent if layout == "title" else fg, 1.35, stroke=int(2 * s))
    if tl and bl:
        y += int(30 * s)
    draw_lines(d, bl, fb, W // 2, y, fg, 1.45, stroke=int(1 * s))
    img.save(out)
    return out


def caption_chunks(text, max_words):
    """Split narration into balanced chunks (no one-word orphans)."""
    words = str(text).split()
    if not words:
        return []
    n = math.ceil(len(words) / max_words)
    size = math.ceil(len(words) / n)
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


def make_caption(text, W, H, out, style=None):
    """Burned caption box: style.panel_color (alpha 175 default), font >= 4.5% of H (style.caption_size @1080)."""
    s = H / 1080
    style = style or {}
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font("caption", max(int(style.get("caption_size", 50) * s), math.ceil(H * 0.045)))
    lines = wrap(text, f, int(W * 0.8))
    lh = int(f.size * 1.4)
    top = H - int(70 * s) - lh * len(lines)
    widest = max(f.getlength(l, **text_kwargs(l)) for l in lines)
    pad = int(18 * s)
    d.rounded_rectangle([W // 2 - widest / 2 - pad * 2, top - pad, W // 2 + widest / 2 + pad * 2,
                         top + lh * len(lines) + pad // 2], radius=int(14 * s), fill=panel_fill(style, 175))
    draw_lines(d, lines, f, W // 2, top + int(pad * 0.45), (255, 255, 255, 255), 1.4)
    img.save(out)
    return out


# ------------------------------------------------------------- the project
def load(project):
    p = Path(project)
    tl = json.loads((p / "timeline.json").read_text(encoding="utf-8"))
    tl["_dir"] = p
    return tl


def resolve(tl, rel):
    if not rel:
        return None
    path = Path(rel)
    if not path.is_absolute():
        path = tl["_dir"] / rel
    if not path.exists():
        raise SystemExit(f"missing file: {path}")
    return path


def narration_words(scene):
    return len(str(scene.get("narration", "")).split())


def scene_duration(tl, scene):
    lang = tl.get("language", "ar")
    pad = float(tl.get("scene_padding", 0.7))
    if scene.get("duration"):
        return float(scene["duration"])
    if scene.get("audio"):
        return probe_duration(resolve(tl, scene["audio"])) + pad
    if scene.get("narration"):
        return round(narration_words(scene) / WORDS_PER_SEC.get(lang, 2.3) + pad, 2)
    return 5.0


def cmd_estimate(args):
    tl = load(args.project)
    total, words = 0.0, 0
    print(f"{'#':>3}  {'id':<10} {'words':>5} {'sec':>7}  title")
    for i, sc in enumerate(tl["scenes"], 1):
        d = scene_duration(tl, sc)
        total += d
        words += narration_words(sc)
        print(f"{i:>3}  {sc.get('id', ''):<10} {narration_words(sc):>5} {d:>7.1f}  {sc.get('title', '')[:40]}")
    target = tl.get("target_seconds")
    print(f"\nscenes: {len(tl['scenes'])}   narration words: {words}   "
          f"estimated length: {int(total // 60)}:{int(total % 60):02d} ({total:.0f}s)")
    if target:
        diff = total - target
        print(f"target: {target}s -> {'+' if diff >= 0 else ''}{diff:.0f}s "
              f"({'OK' if abs(diff) <= target * 0.05 else 'ADJUST the script'})")


# ------------------------------------------------------------------ render
def render_scene(tl, i, scene, work, W, H, fps, preset, style, crf=20, threads=0):
    D = scene_duration(tl, scene)
    seg = work / f"seg_{i:03d}.mp4"
    fade = float(tl.get("transition", {}).get("duration", 0.4))
    # per-scene transition: "fade" (fade_in/fade_out, default 0.3 s, from/to black inside the clip),
    # "cut" (no fade unless fade_in/fade_out given); absent = old global fade (transition.duration)
    tr = scene.get("transition")
    dfl = 0.3 if tr == "fade" else 0.0 if tr == "cut" else fade
    fi = float(scene.get("fade_in", dfl)); fo = float(scene.get("fade_out", dfl))
    inputs, filters = [], []

    bg = scene.get("background", style.get("background", "#101820"))
    media = None if str(bg).startswith("#") else resolve(tl, bg)
    if media is None:
        inputs += ["-f", "lavfi", "-i", f"color=c={bg}:s={W}x{H}:r={fps}:d={D:.3f}"]
        filters.append("[0:v]format=yuv420p[bg]")
    elif media.suffix.lower() in VIDEO_EXT:
        inputs += ["-stream_loop", "-1", "-i", str(media)]
        filters.append(f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                       f"fps={fps},trim=duration={D:.3f},setpts=PTS-STARTPTS,format=yuv420p[bg]")
    else:
        frames = int(math.ceil(D * fps))
        inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{D:.3f}", "-i", str(media)]
        if scene.get("kenburns", True):
            zin = scene.get("zoom", "in") == "in"
            z = "min(1+0.12*on/{0},1.12)".format(frames) if zin else "max(1.12-0.12*on/{0},1)".format(frames)
            k = 2 if W <= 1920 else 1.5   # oversample for smooth motion; less at 4K to keep it fast
            kw, kh = int(W * k) // 2 * 2, int(H * k) // 2 * 2
            filters.append(f"[0:v]scale={kw}:{kh}:force_original_aspect_ratio=increase,crop={kw}:{kh},"
                           f"zoompan=z='{z}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={fps},"
                           f"trim=duration={D:.3f},format=yuv420p[bg]")
        else:
            filters.append(f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                           f"fps={fps},trim=duration={D:.3f},format=yuv420p[bg]")
        if scene.get("dim", 0.0 if not (scene.get("title") or scene.get("text")) else 0.25):
            a = scene.get("dim", 0.25)
            filters[-1] = filters[-1].replace("format=yuv420p[bg]",
                                              f"eq=brightness=-{a}:saturation=0.9,format=yuv420p[bg]")

    # text card
    has_caps = bool(scene.get("narration")) and tl.get("captions", True)
    card = make_card(scene, W, H, style, work / f"card_{i:03d}.png", captions=has_caps)
    inputs += ["-i", str(card)]
    last, idx = "bg", 1
    filters.append(f"[{last}][{idx}:v]overlay=0:0:format=auto[v{idx}]")
    last, idx = f"v{idx}", idx + 1

    # captions (burned) from narration
    srt_items = []
    voice_start = float(tl.get("voice_delay", 0.3))
    narr = scene.get("narration", "")
    if narr and tl.get("captions", True):
        chunks = caption_chunks(narr, int(tl.get("caption_words", 8)))
        span = max(D - voice_start - 0.4, 0.5)
        total_chars = sum(len(c) for c in chunks)
        t = voice_start
        for k, ch in enumerate(chunks):
            dur = span * len(ch) / total_chars
            png = make_caption(ch, W, H, work / f"cap_{i:03d}_{k:02d}.png", style)
            inputs += ["-i", str(png)]
            filters.append(f"[{last}][{idx}:v]overlay=0:0:enable='between(t,{t:.3f},{t + dur:.3f})'[v{idx}]")
            srt_items.append((t, t + dur, ch))
            last, idx, t = f"v{idx}", idx + 1, t + dur

    fparts = ([f"fade=t=in:st=0:d={fi}"] if fi > 0 else []) + \
             ([f"fade=t=out:st={max(D - fo, 0):.3f}:d={fo}"] if fo > 0 else [])
    # global colour grade (timeline "grade"): applied per scene inside the existing encode = no extra pass
    g = GRADES.get(tl.get("grade") or "none")
    if g is None:
        sys.exit(f"unknown grade: {tl.get('grade')} (use one of {', '.join(GRADES)})")
    if g:
        fparts = [g] + fparts
    filters.append(f"[{last}]{','.join(fparts) or 'null'}[vout]")

    # audio: voice or silence
    if scene.get("audio"):
        inputs += ["-i", str(resolve(tl, scene["audio"]))]
        filters.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"adelay={int(voice_start * 1000)}|{int(voice_start * 1000)},"
                       f"apad,atrim=duration={D:.3f},afade=t=out:st={max(D - 0.25, 0):.3f}:d=0.25[aout]")
    else:
        inputs += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]
        filters.append(f"[{idx}:a]atrim=duration={D:.3f}[aout]")

    cmd = ["ffmpeg", "-y", "-hide_banner"] + inputs + [
        "-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]",
        "-t", f"{D:.3f}", "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-profile:v", "high", "-threads", str(threads),
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(seg)]
    run(cmd)
    return seg, D, srt_items


def fmt_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def cmd_cards(args):
    tl = load(args.project)
    W, H = tl.get("resolution", [1920, 1080])
    out = tl["_dir"] / "build" / "cards"
    out.mkdir(parents=True, exist_ok=True)
    for i, sc in enumerate(tl["scenes"], 1):
        make_card(sc, W, H, tl.get("style", {}), out / f"card_{i:03d}.png",
                  captions=bool(sc.get("narration")) and tl.get("captions", True))
    print(f"cards written to {out}")


def cmd_render(args):
    tl = load(args.project)
    W, H = tl.get("resolution", [1920, 1080])
    fps = int(tl.get("fps", 30))
    profiles = {"540p": (960, 540), "720p": (1280, 720), "hd": (1920, 1080), "4k": (3840, 2160)}
    if args.profile:
        W, H = profiles[args.profile] if tl.get("resolution", [1920, 1080])[0] >= tl.get("resolution", [1920, 1080])[1] \
            else profiles[args.profile][::-1]
    crf = int(tl.get("crf", 18 if W >= 3840 else 20))
    if args.draft:
        W, H, preset, crf = W // 2 if W <= 1920 else 960, H // 2 if W <= 1920 else 540, "veryfast", 26
    else:
        preset = tl.get("preset", "medium")
    style = tl.get("style", {})
    build = tl["_dir"] / "build"
    work = build / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    from concurrent.futures import ThreadPoolExecutor
    n = len(tl["scenes"])
    jobs = max(1, args.jobs or min(4, os.cpu_count() or 1))
    threads = max(1, (os.cpu_count() or 1) // jobs)
    print(f"rendering {n} scenes at {W}x{H} ({jobs} parallel jobs)", flush=True)
    with ThreadPoolExecutor(jobs) as pool:
        futs = [pool.submit(render_scene, tl, i, sc, work, W, H, fps, preset, style, crf, threads)
                for i, sc in enumerate(tl["scenes"], 1)]
        results = []
        for i, f in enumerate(futs, 1):
            results.append(f.result())
            print(f"  [{i}/{n}] {tl['scenes'][i - 1].get('id', i)}  {results[-1][1]:.1f}s", flush=True)

    segs, srt, chapters, t0 = [], [], [], 0.0
    for sc, (seg, D, items) in zip(tl["scenes"], results):
        segs.append(seg)
        srt += [(t0 + a, t0 + b, txt) for a, b, txt in items]
        if sc.get("chapter"):
            chapters.append((t0, sc["chapter"]))
        t0 += D

    concat = work / "concat.txt"
    concat.write_text("".join(f"file '{s.name}'\n" for s in segs))
    joined = work / "joined.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(joined)])

    tag = "_draft" if args.draft else ("_4k" if W >= 3840 else ("" if W == 1920 or H == 1920 else f"_{min(W, H)}p"))
    name = tl.get("output", "final") + tag
    final = build / f"{name}.mp4"
    music = tl.get("music") or {}
    lufs = float(tl.get("loudness_lufs", -14))
    if music.get("file"):
        mvol = float(music.get("volume", 0.18))
        mix = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={mvol},"
               f"afade=t=in:d=2,afade=t=out:st={max(t0 - 3, 0):.2f}:d=3[m];"
               f"[0:a]asplit=2[voice][sc];"
               f"[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
               f"[voice][duck]amix=inputs=2:duration=first:normalize=0")
        audio_in = ["-i", str(joined), "-stream_loop", "-1", "-i", str(resolve(tl, music["file"]))]
    else:
        mix, audio_in = "[0:a]anull", ["-i", str(joined)]
    # loudness pass 1: measure
    ln = f"loudnorm=I={lufs}:TP=-1.5:LRA=11"
    log = run(["ffmpeg", "-hide_banner", "-nostats"] + audio_in + [
        "-filter_complex", f"{mix},{ln}:print_format=json[a]", "-map", "[a]", "-t", f"{t0:.3f}",
        "-f", "null", "-"]).stderr
    m = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    ln2 = (f"{ln}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
           f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    # pass 2: apply
    run(["ffmpeg", "-y"] + audio_in + [
        "-filter_complex", f"{mix},{ln2},aresample=48000[a]", "-map", "0:v", "-map", "[a]", "-t", f"{t0:.3f}",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(final)])

    (build / f"{name}.srt").write_text(
        "".join(f"{k}\n{fmt_srt(a)} --> {fmt_srt(b)}\n{txt}\n\n" for k, (a, b, txt) in enumerate(srt, 1)),
        encoding="utf-8")
    if chapters:
        if chapters[0][0] > 0:
            chapters.insert(0, (0.0, "Intro"))
        (build / f"{name}_chapters.txt").write_text(
            "".join(f"{int(a // 60)}:{int(a % 60):02d} {c}\n" for a, c in chapters), encoding="utf-8")
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    print(f"\nDONE  {final}  ({int(t0 // 60)}:{int(t0 % 60):02d})")


# ---------------------------------------------------------------------- QA
def cmd_qa(args):
    v = Path(args.video)
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(v)]).stdout)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    aus = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    num, den = map(int, vs["r_frame_rate"].split("/"))
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(v),
                          "-vf", "blackdetect=d=1.0:pix_th=0.08", "-af", "ebur128=framelog=quiet,silencedetect=n=-45dB:d=3",
                          "-f", "null", "-"], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    lufs = float(m[-1]) if m else None
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)
    # ignore the intended fade-out in the last 4 seconds
    silences = [x for x in re.findall(r"silence_start: ([\d.]+)", log) if float(x) < dur - 4]

    checks = []
    def chk(name, ok, detail):
        checks.append((("PASS" if ok else "FAIL"), name, detail))
    sizes = [(960, 540), (1280, 720), (1920, 1080), (3840, 2160)]
    chk("Resolution (16:9 / 9:16 standard)", (vs["width"], vs["height"]) in sizes + [(h, w) for w, h in sizes],
        f"{vs['width']}x{vs['height']}")
    chk("Frame rate", abs(num / den - round(num / den)) < 0.01 and round(num / den) in (24, 25, 30, 60),
        f"{num / den:.2f} fps")
    chk("Video codec", vs["codec_name"] == "h264" and vs.get("pix_fmt") == "yuv420p",
        f"{vs['codec_name']} / {vs.get('pix_fmt')}")
    br = float(info["format"].get("bit_rate", 0)) / 1e6
    checks.append(("INFO", "Bitrate", f"{br:.1f} Mbps"))
    chk("Audio present", bool(aus), f"{aus[0]['codec_name']} {aus[0].get('sample_rate')} Hz" if aus else "none")
    chk("Loudness (-14 LUFS +/-1.5)", lufs is not None and abs(lufs + 14) <= 1.5, f"{lufs} LUFS")
    chk("No black gaps > 1s", not blacks, f"{len(blacks)} found " + ", ".join(f"{float(a):.1f}s" for a, _ in blacks[:8]))
    chk("No silences > 3s", not silences, f"{len(silences)} found " + ", ".join(f"{float(a):.1f}s" for a in silences[:8]))
    if args.target:
        chk(f"Duration (target {args.target}s +/-5%)", abs(dur - args.target) <= args.target * 0.05,
            f"{int(dur // 60)}:{int(dur % 60):02d} ({dur:.1f}s)")
    else:
        checks.append(("INFO", "Duration", f"{int(dur // 60)}:{int(dur % 60):02d} ({dur:.1f}s)"))

    fails = sum(1 for c in checks if c[0] == "FAIL")
    report = [f"# QA report: {v.name}", "", f"**Result: {'PASS' if not fails else f'{fails} FAIL'}**", "",
              "| Status | Check | Detail |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in checks]
    text = "\n".join(report) + "\n"
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    sys.exit(1 if fails else 0)


def cmd_new(args):
    dst = ROOT / "projects" / args.name
    if dst.exists():
        raise SystemExit(f"exists: {dst}")
    shutil.copytree(ROOT / "projects" / "_template", dst)
    print(f"created {dst}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new"); s.add_argument("name"); s.set_defaults(fn=cmd_new)
    s = sub.add_parser("estimate"); s.add_argument("project"); s.set_defaults(fn=cmd_estimate)
    s = sub.add_parser("cards"); s.add_argument("project"); s.set_defaults(fn=cmd_cards)
    s = sub.add_parser("render"); s.add_argument("project")
    s.add_argument("--draft", action="store_true", help="fast low-resolution preview (960x540)")
    s.add_argument("--profile", choices=["540p", "720p", "hd", "4k"],
                   help="override output resolution: 540p=960x540, 720p=1280x720, hd=1920x1080, 4k=3840x2160")
    s.add_argument("--jobs", type=int, help="scenes rendered in parallel (default: up to 4)")
    s.add_argument("--keep", action="store_true", help="keep intermediate segments")
    s.set_defaults(fn=cmd_render)
    s = sub.add_parser("qa"); s.add_argument("video"); s.add_argument("--target", type=float)
    s.add_argument("--out"); s.set_defaults(fn=cmd_qa)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
