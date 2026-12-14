# سجل الأصول - اليوم 5

- `media/chars/{rin,kage}/` (11 جزءًا + rig.json لكل شخصية): مصمَّمة محليًا بـ cairocffi عبر `media/make_chars.py`، ملكية الفريق، بلا مصادر خارجية، صرف 0.
- `media/chars/*/head_{calm,fierce,shock}.png` (+ head.png = calm): مصمَّمة محليًا من نفس الدالة draw_head، ملكية الفريق، صرف 0.
- `media/closeups/{rin_eyes,kage_mask,blade_drop}.png` (1920x1080): مصمَّمة محليًا (الرأس نفسه مكبّرًا + رسم متجهي للنصل)، ملكية الفريق، صرف 0.
- `media/bg/{sky,mountains,ground}.png` (2880x1080): مصمَّمة محليًا (قمر وغيوم، خيزران بعيد، خيزران قريب وأرض مبتلة)، ملكية الفريق، صرف 0.
- `media/chars_check.png`: لوحة فحص داخلية، لا تُستعمل في الفيديو.

## الموشن - اليوم 5 (أنميشن أنمي)
| الملف | المصدر | الترخيص |
|---|---|---|
| media/sh01.mp4 ... media/sh11.mp4 (1280x720، 30fps، 60.0 ث) | مولَّدة محليًا بـ pipeline/anim.py من media/shots/sh*.json (make_shots.py) بأجزاء المصمم وخلفياته | ملك الفريق، صرف 0 |
| media/props/leaf.png، drop14.png، drop24.png، scarf_piece.png | مرسومة إجرائيًا بـ Pillow داخل make_shots.py | ملك الفريق |
| media/anim_check.png | لوحة فحص (إطاران لكل لقطة، بعد آخر تصيير) | داخلي |
