#!/usr/bin/env python3
"""make_brand.py - day 02 brand sheet -> ../brand.pdf (2 pages, Pillow only).

Page 1: colours (hex, role, measured contrast) + Tajawal type scale + rules.
Page 2: do / don't examples, rendered live from make_cards.py at thumbnail size.
    python3 make_brand.py [--preview DIR]   # also writes page PNGs for review
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_cards import (ACCENT, AR, BG, TEXT, card_hook, card_step, base, contrast, font, rgb)  # noqa: E402

PW, PH, M = 1754, 1240, 90          # A4 landscape @150 dpi, page margin
GREY = "#4A5568"                    # demo only: the low-contrast "don't" colour


def T(img, xy, s, weight, px, color, anchor="ra", ltr=False):
    kw = {"direction": "ltr"} if ltr else AR       # hex codes: LTR, or "#" jumps to the end
    ImageDraw.Draw(img).text(xy, s, font=font(weight, px), fill=rgb(color), anchor=anchor, **kw)


def page_colours():
    img = Image.new("RGB", (PW, PH), rgb(BG))
    d = ImageDraw.Draw(img)
    T(img, (PW - M, M), "هوية الفيديو: الألوان والخط", "ExtraBold", 64, ACCENT)
    d.line([(M, M + 95), (PW - M, M + 95)], fill=rgb(ACCENT), width=3)
    T(img, (PW - M, 230), "الألوان (ثلاثة فقط)", "Bold", 40, TEXT)
    sw = [(BG, "كحلي عميق", "الخلفية"), (ACCENT, "كهرماني", "العناوين والعقد والخطوط"),
          (TEXT, "أبيض دافئ", "النص والترجمة")]
    w, gap, y = 470, 62, 300
    for i, (c, name, role) in enumerate(sw):
        x1 = PW - M - i * (w + gap)
        d.rounded_rectangle([x1 - w, y, x1, y + 190], radius=18, fill=rgb(c), outline=rgb(TEXT), width=2)
        T(img, (x1, y + 215), name, "Bold", 36, TEXT)
        T(img, (x1, y + 265), c, "Regular", 32, ACCENT, ltr=True)
        T(img, (x1, y + 312), role, "Regular", 30, TEXT)
    T(img, (PW - M, 700), f"التباين: كهرماني على كحلي {contrast(rgb(ACCENT), rgb(BG)):.2f}:1"
      f"   ،   أبيض دافئ على كحلي {contrast(rgb(TEXT), rgb(BG)):.2f}:1   (المطلوب 4.5 أو أكثر)",
      "Regular", 30, TEXT)
    T(img, (PW - M, 790), "الخط: Tajawal (رخصة OFL)", "Bold", 40, TEXT)
    for i, (wt, px, s) in enumerate([("ExtraBold", 72, "عنوان ExtraBold: 96 بكسل أو أكثر عند 1080p"),
                                     ("Bold", 48, "ثانوي Bold: 48 بكسل أو أكثر"),
                                     ("Regular", 40, "ترجمة Regular: 44 بكسل (vt.py)")]):
        T(img, (PW - M, 860 + i * 95), s, wt, px, ACCENT if i == 0 else TEXT)
    T(img, (PW - M, 1150), "الهامش الآمن 10٪ لكل نص داخل الصورة   ،   الأحجام نسبية لارتفاع الإطار",
      "Regular", 30, TEXT)
    return img


def check(d, x, y, s, ok):
    if ok:
        d.line([(x, y + s * 0.55), (x + s * 0.38, y + s), (x + s, y)], fill=rgb(ACCENT), width=8, joint="curve")
    else:
        d.line([(x, y), (x + s, y + s)], fill=rgb(TEXT), width=8)
        d.line([(x + s, y), (x, y + s)], fill=rgb(TEXT), width=8)


def thumbs(tw, th):
    r = []
    do_ = [card_step(tw, th, r, 2), card_step(tw, th, r, 3), card_hook(tw, th, r, lit=True)]
    # do 2: panel in brand colour, fitted to the text width
    im = do_[1]; d = ImageDraw.Draw(im); f = font("Bold", round(0.072 * th))
    bb = d.textbbox((tw / 2, 0.68 * th), "3 الصورة", font=f, anchor="mm", **AR)
    d.rounded_rectangle([bb[0] - 14, 0.60 * th, bb[2] + 14, 0.76 * th], radius=8, fill=rgb(BG), outline=rgb(ACCENT), width=2)
    d.text((tw / 2, 0.68 * th), "3 الصورة", font=f, fill=rgb(TEXT), anchor="mm", **AR)
    dont = [card_step(tw, th, r, 3), base(tw, th), base(tw, th)]
    d = ImageDraw.Draw(dont[0])                              # full-width black panel
    d.rectangle([0, 0.60 * th, tw, 0.76 * th], fill=(0, 0, 0))
    d.text((tw / 2, 0.68 * th), "3 الصورة", font=f, fill=rgb(TEXT), anchor="mm", **AR)
    ImageDraw.Draw(dont[1]).text((tw / 2, th / 2), "نص باهت", font=font("Bold", round(0.16 * th)),
                                 fill=rgb(GREY), anchor="mm", **AR)
    ImageDraw.Draw(dont[2]).text((0.97 * tw, th / 2), "كيف يولد فيديو", font=font("ExtraBold", round(0.36 * th)),
                                 fill=rgb(TEXT), anchor="rm", **AR)
    return do_, dont


def page_examples():
    img = Image.new("RGB", (PW, PH), rgb(BG))
    d = ImageDraw.Draw(img)
    T(img, (PW - M, M), "أمثلة: افعل / لا تفعل", "ExtraBold", 64, ACCENT)
    d.line([(M, M + 95), (PW - M, M + 95)], fill=rgb(ACCENT), width=3)
    tw, th = 384, 216
    do_, dont = thumbs(tw, th)
    cap_do = ["العقدة النشطة تتقدّم مع رقم الخطوة", "لوحة العنوان بلون الهوية وبعرض النص",
              "نص الخطّاف داخل الهامش الآمن 10٪"]
    cap_dont = ["لوحة سوداء بعرض الشاشة كلها",
                f"نص رمادي بتباين {contrast(rgb(GREY), rgb(BG)):.1f}:1 (أقل من 4.5)",
                "نص يتجاوز الهامش الآمن ويُقص"]
    cols = [(PW - M, "افعل", True, do_, cap_do), (PW // 2 - 40, "لا تفعل", False, dont, cap_dont)]
    for xr, head, ok, ims, caps in cols:
        T(img, (xr - 70, 230), head, "Bold", 44, TEXT)
        check(d, xr - 50, 236, 42, ok)
        for i, (im, cap) in enumerate(zip(ims, caps)):
            y = 320 + i * 300
            img.paste(im, (xr - tw, y))
            d.rectangle([xr - tw, y, xr, y + th], outline=rgb(ACCENT if ok else TEXT), width=2)
            T(img, (xr, y + th + 18), cap, "Regular", 28, TEXT)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", help="also save page PNGs here")
    a = ap.parse_args()
    pages = [page_colours(), page_examples()]
    out = HERE.parent / "brand.pdf"
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=150)
    print(f"wrote {out} ({len(pages)} pages)")
    if a.preview:
        for i, p in enumerate(pages, 1):
            p.save(Path(a.preview) / f"brand_p{i}.png")


if __name__ == "__main__":
    main()
