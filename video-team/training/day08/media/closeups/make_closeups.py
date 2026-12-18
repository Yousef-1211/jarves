# Day 7 missing close-ups (coordinator, no agent). 1920x1080 stills:
# blurred plate background + enlarged character part / prop, soft vignette.
from PIL import Image, ImageFilter, ImageDraw
import os
D = os.path.dirname(os.path.abspath(__file__)); M = os.path.dirname(D)
W, H = 1920, 1080
def bg(plate, blur=18, dark=0.85, crop=None):
    im = Image.open(f"{M}/plates/{plate}.png").convert("RGB")
    if crop: im = im.crop(crop).resize((W, H), Image.LANCZOS)
    im = im.filter(ImageFilter.GaussianBlur(blur))
    return Image.eval(im, lambda v: int(v * dark))
def vignette(im):
    m = Image.new("L", (W, H), 0); d = ImageDraw.Draw(m)
    d.ellipse((-300, -250, W + 300, H + 250), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(160))
    return Image.composite(im, Image.eval(im, lambda v: int(v * 0.55)), m)
def put(im, path, h, cx, cy, rot=0):
    s = Image.open(path).convert("RGBA"); s = s.crop(s.getbbox())
    s = s.resize((round(s.width * h / s.height), h), Image.LANCZOS)
    if rot: s = s.rotate(rot, expand=True, resample=Image.BICUBIC)
    # soft drop shadow
    sh = Image.new("RGBA", s.size, (0, 0, 0, 0)); sh.putalpha(s.getchannel("A").point(lambda a: a * 0.35))
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    im.paste(sh, (cx - s.width // 2 + 18, cy - s.height // 2 + 22), sh)
    im.paste(s, (cx - s.width // 2, cy - s.height // 2), s)
    return im
C = f"{M}/chars"
for face in ["calm", "laugh", "smile", "talk", "shock"]:
    im = put(bg("cafe").convert("RGBA"), f"{C}/kaito/front/head_{face}.png", 900, 960, 590)
    vignette(im.convert("RGB")).save(f"{D}/kaito_face{'' if face == 'calm' else '_' + face}.png")
for hand in ["open", "point", "fist"]:
    im = put(bg("street_eye").convert("RGBA"), f"{C}/hana/q34/hand_f_{hand}.png", 700, 960, 560, rot=165)
    vignette(im.convert("RGB")).save(f"{D}/hana_hand{'' if hand == 'open' else '_' + hand}.png")
vignette(put(bg("bakery", 22).convert("RGBA"), f"{M}/props/umbrella_closed.png", 960, 960, 560, rot=-20).convert("RGB")).save(f"{D}/umbrella_closed.png")
vignette(put(bg("cafe", 22).convert("RGBA"), f"{M}/props/coffee_cup.png", 640, 960, 620).convert("RGB")).save(f"{D}/coffee_cup.png")
print("ok")
# bakery_window: sharp crop of the bakery plate (window + bread shelf)
Image.open(f"{M}/plates/bakery.png").convert("RGB").crop((360, 240, 1640, 960)).resize((W, H), Image.LANCZOS).save(f"{D}/bakery_window.png")
