# سجل الأصول - اليوم 4

- `media/chars/akai/` (11 جزءًا + rig.json): مصمَّمة محليًا متجهيًا بـ cairocffi عبر `media/make_chars.py`؛ أصلية، ملك الفريق، صرف 0.
- `media/chars/aoi/` (11 جزءًا + rig.json): مصمَّمة محليًا متجهيًا بـ cairocffi عبر `media/make_chars.py`؛ أصلية، ملك الفريق، صرف 0.
- `media/bg/` (sky.png، mountains.png، ground.png بعرض 2880×1080): مصمَّمة محليًا بـ cairocffi عبر `media/make_chars.py`؛ أصلية، صرف 0. (لوحة الفحص `media/chars_check.png` مشتقة منها.)

## الموشن (اليوم 4) - أنميشن cut-out
- `media/sh01.mp4`..`media/sh08.mp4`: 1280x720، 30fps، libx264 yuv420p crf 18، مدد دقيقة (180/165/180/210/195/210/150/210 إطارًا = 50.0 ث). مولّدة محليًا بـ `video-team/pipeline/anim.py` من `media/shots/shNN.json` (تصميم الحركة: `media/shots/make_shots.py`) + أجزاء المصمم `media/chars/*` وخلفيات `media/bg/*`. صرف: 0. الترخيص: ملك الفريق.
- `media/anim_check.png`: لوحة فحص (إطاران لكل لقطة، أحدهما لحظة التلامس).
- اصطلاحات محسومة: الزوايا موجبة مع عقارب الساعة (اصطلاح الكاتب، الفن بوضع الراحة)؛ `world_dy: 132` ينقل ورك الكاتب 650 إلى أرض الفن 782؛ زوايا الساقين مطلقة (المحرّك يعوّض ميل الجذع)؛ السيف المغروس prop من `chars/aoi/sword.png` طرفه عند (2150, 985).
