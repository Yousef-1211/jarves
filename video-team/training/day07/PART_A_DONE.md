# اليوم 7 - تسليم الجلسة الصباحية (الجزء أ) → لجلسة الليل
الجزء أ اكتمل في 2026-12-16 صباحًا. الصرف المدفوع 0. **اقرأ هذا الملف بدل إعادة قراءة كل شيء.**

## ما جُهّز (المسارات نسبةً إلى video-team/training/day07/)
- **السيناريو:** `script.md` (اصطلاحات: الأفعال المربوطة بـ `+` تُنفَّذ بالتتابع، fx المتعددة بـ `+`، هانا تسير دائمًا من اليمين لليسار)، `shots.csv` (44 لقطة، 300.0 ث بالضبط، أفعال المكتبة فقط، 22 لقطة كبيرة)، `timeline.json` (sh01..sh44 → media/shNN.mp4، 1920x1080، target 300، estimate OK). مولّد الكاتب: `media/shots/gen_timeline.py`.
- **الشخصيات:** `media/chars/hana/{side,q34,front,back}/` و`media/chars/kaito/{side,q34,front}/` - rig.json + أجزاء + `head_{calm,talk,smile,shock,laugh}.png` (back: head.png) + `hand_<side>_<open|fist|point>.png` (اليد ابن arm_lower عند الرسغ؛ التبديل بتغيير "file" فقط). المرجع: `media/chars/README.md`. السكربت `media/make_chars.py --check` (exit 0).
- **المقاسات (مقياس 1):** هانا 696px (6.57 رأس)، الحوض←النعلين 379، مفصل الورك←النعلين 353. كايتو 721px (6.55)، 407/381. اصطلاح الزوايا عند المصمم: الموجب = عكس عقارب الساعة على الشاشة (anim.py يوحّد ذلك في DES() منذ اليوم 6). في front: _l/_r = يسار/يمين الشاشة.
- **props:** `media/props/{bread_bag,umbrella_open,umbrella_closed,coffee_cup}.png` + `props.json` (نقطة المقبض grip).
- **اللوحات 3D:** `media/plates/{street_wide,street_eye,street_high,street_low,bakery,cafe,station}.png` (1920x1080) + `street_dolly/0001-0150.png` و`street_dolly.mp4` (5 ث؛ 15fps مكرّرة إلى 30). `plates/layout.json` (floor_y، char_h):
  | لوحة | floor_y | char_h |
  |---|---|---|
  | street_wide | 1067 | 225 |
  | street_eye | 981 | 423 |
  | street_high | 1065 | 89 (تأسيسية فقط) |
  | street_low | 844 | 563 |
  | bakery | 1003 | 563 |
  | cafe | 985 | 567 |
  | station | 1066 | 360 |
  scale الممثل = char_h / طول الشخصية (هانا 696). الأداة `video-team/pipeline/city3d.py` (`--plates a,b --no-dolly` لإعادة لوحات محددة؛ صار يدمج layout.json بدل الكتابة فوقه). النص العربي في اللافتات صار بـ raqm (أُصلح "طازج/مقهى/قهوة").
- **كلوز-أب:** `media/closeups/hana_eyes.png` (من اليوم 6). **ناقص** (أضافها الكاتب في shots.csv): `hana_hand`, `kaito_face`, `bakery_window`, `umbrella_closed`, `coffee_cup` → اصنعها ليلًا بلا عميل: تكبير أجزاء الشخصيات/props على خلفية مضبّبة من اللوحة، و bakery_window قصّ من plates/bakery.png.
- **الموسيقى:** `audio/music.wav` (300 ث). **لوحة الفحص:** `media/day07_partA_check.png`.

## عيوب معروفة (لا تمنع الليل)
شعر كايتو محيطه مسنّن كالتاج؛ أصابع اليد المفتوحة تلتصق بالأحجام الصغيرة؛ street_high صغيرة جدًا للتمثيل.

## توكن الجزء أ
| العميل | توكن | استدعاءات |
|---|---|---|
| الكاتب | 60k | 3 |
| المصمم | 182k | 4 |
| المونتير/3D | 133k | 5 |
| المجموع | ≈375k | 12 |

## الجزء ب (الليل) - حسب PLAN.md
1. الموشن (≤ 7): مكتبة الأفعال في anim.py + `media/shots/make_shots.py` يقرأ shots.csv وlayout.json + تصيير sh01..sh44 بحجم 1920x1080 (4 أنوية) + الكلوز-أب الناقصة إن لم يصنعها المنسّق.
2. المنسّق: `vt.py render training/day07 --profile hd` + `qa --target 300` + لوحة تلامس.
3. المخرج (≤ 3) ثم السجلات والتوكن والإرسال.
