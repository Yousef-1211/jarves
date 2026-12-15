# سجل الأصول - اليوم 6

## المصمم (2026-12-15) - كل الأصول مرسومة محليًا بـ cairo من `media/make_chars.py`، شخصية وخلفيات أصلية، بلا مصدر خارجي أو ترخيص، صرف 0
- `media/chars/hana/{side,q34,front}/` (torso + 8 أطراف + rig.json لكل زاوية؛ الأمامي _l/_r = يسار/يمين الشاشة): مصمَّمة، أصلية.
- `media/chars/hana/<view>/head_{calm,talk,smile,shock}.png` + head.png (12 وجهًا بنفس pivot لكل زاوية): مصمَّمة، أصلية.
- `media/bg/wall.png` + `board.png` + `desks.png` + `layout.json` (فصل نهاري 2880x1080: جدار ونوافذ مشمسة، سبورة خضراء فارغة، صف مقاعد أمامي): مصمَّمة.
- `media/bg/outside.png` (فناء وأشجار وسياج 2880x1080): مصمَّمة.
- `media/closeups/hana_eyes.png` (1920x1080، وجه أمامي shock مكبّر x15 + خطوط تركيز): مصمَّمة.
- `media/chars_check.png`: لوحة فحص داخلية (لا تدخل الفيديو).

## الموشن (اليوم 6) - كله محلي، صرف 0
| الملف | المصدر | الترخيص |
|---|---|---|
| media/sh01.mp4 ... media/sh09.mp4 (1280x720، 30fps، 45.0 ث، أنميشن cut-out على twos) | pipeline/anim.py + media/shots/make_shots.py (shNN.json) من فن المصمم (chars/hana/{side,q34,front}، bg، closeups) | أصلي للفريق |
| media/bg/wall_win.png | مشتق من bg/wall.png بإزالة لون الزجاج (68٪) ليظهر bg/outside.png خلف النوافذ (parallax 0.3) | أصلي للفريق |
| media/props/sweat.png | قطرة عرق مرسومة بـ Pillow داخل make_shots.py | أصلي للفريق |
| media/anim_check.png | لوحة فحص: إطاران لكل لقطة بعد آخر تصيير | داخلي |
