# دفتر خبرة: المونتير

هذا الملف هو ذاكرة العميل بين الجلسات. يبدأ فارغًا (من الصفر) ويُكتب فيه بعد كل يوم تدريب ومشروع،
بالصيغة الموجودة في `standards.md`. يُقرأ كاملًا قبل أي مهمة.

## القواعد المعتمدة
(تُرحَّل إلى هنا القواعد التي ثبتت صحتها في أكثر من مهمة)

## ورقة غش vt.py
**مراحل الكود:** `load` (timeline.json + `_dir`) ← `scene_duration` (duration > مدة audio + padding > كلمات÷2.25 + padding > 5 ث) ←
`make_card` (PNG شفاف بالعنوان/النص: title/center/lower) و`make_caption` (ترجمة محروقة مقسّمة `caption_words`) ←
`render_scene` لكل مشهد (خلفية لون/صورة Ken Burns zoompan/فيديو + dim + بطاقة + ترجمات + fade 0.4 + صوت أو صمت) على التوازي ←
concat بلا إعادة ترميز ← مزج الموسيقى (loop، afade دخول 2 ث وخروج 3 ث، ducking بـ sidechaincompress) ← loudnorm مرحلتين (-14 LUFS، TP -1.5) ← SRT + فصول.
`qa`: ffprobe (دقة/fps/ترميز/صوت) + ebur128 + blackdetect (d=1، pix_th=0.08) + silencedetect (-45dB، 3 ث، يتجاهل آخر 4 ث) + المدة ±5٪.

| أمر | ملاحظة |
|---|---|
| `vt.py new <name>` | ينسخ `_template` إلى `projects/<name>` |
| `vt.py estimate <p>` | يطبع OK إن كان ضمن ±5٪. يتوقف على أي ملف `audio` مفقود |
| `vt.py cards <p>` | `build/cards/card_NNN.png` بدقة timeline (لا profile) |
| `vt.py render <p> --profile 540p\|720p\|hd\|4k [--jobs N] [--keep]` | الاسم: `<output>_540p.mp4`، hd بلا لاحقة، `_4k` |
| `vt.py render <p> --draft` | نصف الدقة، veryfast، CRF 26 → `<output>_draft.mp4` |
| `vt.py qa <mp4> --target S --out qa.md` | exit 1 عند أي FAIL |

**حقول المشهد:** `id, chapter, layout(title/center/lower), title, text, narration, audio, background(#hex أو مسار), zoom(in/out), kenburns(false), dim, duration, transition("fade"/"cut"), fade_in, fade_out`. غياب transition = fade القديم العام (transition.duration 0.4) على كل مشهد؛ "fade" = 0.3 ث افتراضيًا من/إلى الأسود؛ "cut" = بلا fade.
**حقول عامة:** `output, target_seconds, resolution, fps, preset, crf, loudness_lufs, captions, caption_words, voice_delay, scene_padding, transition.duration, style{...}, music{file, volume}`. `grade` ("night_anime" | "none"/غياب = بلا تلوين؛ يُضاف لسلسلة فلاتر كل مشهد بلا تمريرة إضافية).

**مزالق:**
- dim التلقائي 0.25 (عند وجود title/text) على خلفية داكنة (#0F1B2D) = qa يرسب بـ "black gap". الحل `"dim": 0` في المشهد.
- `dim: 0` يعمل لأن الكود يفحص القيمة كـ falsy.
- مشهد فيه `audio` يأخذ مدته من الملف ويتجاهل عدد كلمات narration؛ ترجمة طويلة على صوت قصير تُضغط.
- بلا موسيقى ولا صوت = صمت كامل = qa يرسب في الصمت (رأيته في نسخة القالب).
- `--draft` يصدّر 960×540 أصلًا؛ في أيام 540p لا داعي له.
- ملفات `build/` مستثناة في `.gitignore`.
- إطار منتصف المشهد: `ffmpeg -ss T -i v.mp4 -frames:v 1 f.png` حيث T = بداية المشهد + نصف مدته (من estimate).

## السجل اليومي
## 2026-12-13 - اليوم 1
- نجح: كل أوامر vt.py على نسخة القالب (new/estimate/cards/render --draft/render/qa) ثم الحذف. مشروع اليوم: estimate 14.8 ث OK، تصدير 540p في ~8 ث، qa = PASS (-13.7 LUFS، 14.8 ث).
- فشل: أول تصدير رسب في "No black gaps" (2.99-11.89 ث): dim 0.25 فوق خلفية كحلية داكنة. أصلحته بـ `"dim": 0` لـ s02-s04 في timeline. القالب: estimate يتوقف على `audio/s02.wav` المفقود (أنشأت صورة testsrc2 ونغمة sine بديلة)، وqa رسب في الصمت لأنه بلا موسيقى.
- أوامر مفيدة: `blackdetect=d=0.1:pix_th=0.08` لتحديد مدى الفجوة. لوحة إطارات بـ PIL لعرض 5 إطارات في قراءة واحدة.
- قاعدة جديدة: مع خلفية داكنة (luma < ~40/255) ضع `dim: 0` أو أقل من 0.1 قبل التصدير، ولوحة lower تكفي للتباين.

## 2026-12-13 - اليوم 2
- نجح: أضفت لـ make_card (lower) `style.panel_color` (#RRGGBB بشفافية 170، أو #RRGGBBAA) و`style.panel_fit` (عرض اللوحة = أعرض سطر + 60px×s، متمركزة، شريط accent على حافتها اليمنى)؛ غيابهما = السلوك القديم. تصدير 540p في ~15.5 ث، qa = PASS (-13.8 LUFS، 30.0 ث).
- أوامر مفيدة: لوحة 6 إطارات 2×3 بـ PIL من `ffmpeg -ss T` في منتصف كل مشهد، وقراءة واحدة. لا يوجد `/usr/bin/time`؛ استخدم `date +%s.%N`.
- قاعدة جديدة: panel_color بلون الخلفية نفسه (#0F1B2D) يجعل اللوحة شبه غير مرئية؛ مقبول لأن النص فاتح، لكن إن كانت الخلفية فاتحة أو مزدحمة فاختر لونًا أغمق أو شفافية أعلى (#RRGGBBDD).

## 2026-12-13 - اليوم 3
- نجح: `panel_fill(style, alpha)` مشتركة بين لوحة lower وصندوق الترجمة؛ `make_caption(..., style=None)` يأخذ `panel_color` (alpha 175) وخطًا `max(caption_size(50)×s, ceil(4.5%×H))`؛ الاستدعاء القديم بأربع معاملات يعمل. day03: 540p في ~20 ث، qa = PASS (-13.9 LUFS، 60.0 ث)؛ مشاهد بلا title/text = بطاقة شفافة تمامًا ولا dim. فشل: assert عدد الاستبدالات الخاطئ أوقف الباتش أول مرة (كلّفني استدعاء).
- قاعدة جديدة: مع وسائط تحمل نصها مرسومًا ضع `dim: 0` واترك title/text فارغة، وتحقق بـ `make_card(...).getbbox() is None`؛ واحسب assert الباتش قبل التشغيل.

## 2026-12-14 - اليوم 4
- نجح: `transition: "fade"|"cut"` + `fade_in/fade_out` لكل مشهد في render_scene (القيمة 0 تحذف الفلتر، وغياب الحقل = السلوك القديم)؛ fade فقط على حدّي الفصلين sh02←sh03 وsh05←sh06 والباقي cut. 720p في ~21 ث، qa = PASS (-13.9 LUFS، 50.0 ث)، وblackdetect (d=1) لم يرَ fade بـ 0.3+0.3 فلم أعدّل قاعدة الفجوات.
- قاعدة جديدة: في الوسائط المتحركة الجاهزة اضبط كل المشاهد صراحة (`cut` افتراضيًا) لأن الـ fade العام 0.4 القديم يقطع القطع على الحركة، واجعل fade لحدود الفصول فقط.


## 2026-12-14 - اليوم 5
- نجح: `grade` عام في timeline (`GRADES` في vt.py؛ night_anime = colorbalance ظلال زرقاء + eq contrast 1.08/saturation 1.08) يُضاف أول `fparts` في render_scene فلا تمريرة ترميز إضافية (concat يبقى `-c copy`)؛ قيمة مجهولة توقف التصدير. day05: 720p في ~44.0 ث، qa = FAIL؛ fade_in 0.3 لـ sh01 وfade_out 0.5 لـ sh11 والباقي cut صريح؛ card_text لا يقرؤه vt.py.
- قاعدة جديدة: التلوين يوضع قبل fade في السلسلة (التلاشي إلى أسود نقي بعد التلوين)، ويُتحقق منه بمقارنة متوسط RGB لإطار المصدر والناتج لا بالعين وحدها.

## 2026-12-14 - اليوم 5
- نجح: `grade` عام (`GRADES` في vt.py؛ night_anime = colorbalance ظلال زرقاء + eq contrast/saturation 1.08) يُضاف أول `fparts` في render_scene قبل fade، فلا تمريرة ترميز إضافية (concat يبقى `-c copy`)؛ قيمة مجهولة توقف التصدير. day05: 720p في ~56.5 ث، qa = PASS؛ fade_in 0.3 لـ sh01 وfade_out 0.5 لـ sh11 والباقي cut؛ card_text لا يقرؤه vt.py. فشل: `"music": "audio/music.wav"` نصًّا = AttributeError؛ vt.py يريد `{"file": ...}`.
- قاعدة جديدة: افحص شكل `music` في timeline قبل التصدير، وتحقق من التلوين بمقارنة متوسط RGB لإطار المصدر والناتج.

## 2026-12-15 - اليوم 6
- 4ب 3D toon: `python3 pipeline/toon3d.py --out X.mp4 --seconds 3 --size 1280x720 --engine auto`. الوضع auto يجرّب إطارًا بكل محرك: Eevee وWorkbench يفشلان بلا GPU، فيبقى Cycles CPU بنحو 2 ث للإطار في 720p. الـ cel فيه بـ dot(N,L) وColorRamp ثابت (Shader to RGB لا يعمل في Cycles)، وFreestyle يعمل، والسماء تُركَّب بـ ffmpeg فوق film_transparent. الأزمنة في `<stem>.timing.json`.
- قاعدة: 3D toon للقطات الزوايا الحرة القصيرة فقط (تكلفة ثابتة نحو 2 ث للإطار)، والحوار والتعابير بالـ cut-out. سمك خط Freestyle المناسب بين 3 و4px في 720p (2px يبهت).

## 2026-12-16 - اليوم 7 (أ)
- نجح: `pipeline/city3d.py --out media/plates --sheet X.png` يبني شارع أنمي إجرائيًا (1579 كائنًا في ~0.5 ث) ويصيّر 7 لوحات 1080p + dolly؛ Freestyle أحادي الخيط فالأسرع 4 عمّال × خيط واحد (`--jobs 4 --threads 1`): لقطة ثابتة ~27.6 ث/عامل (16 عينة)، إطار dolly ~22.2 ث (10 عينات)، الإجمالي 484.6 ث (15fps rendered, each frame doubled to 30fps (est. second pass 437s over deadline)). `--test` بدقة 33٪ في 12 ث يكشف الأخطاء قبل التصيير الطويل. الخط العربي: assets/fonts/Tajawal-Bold.ttf مع arabic_reshaper+bidi.
- قاعدة: احسب floor_y/char_h بإسقاط القدم والرأس (world_to_camera_view) لا بالتقدير؛ char_h ≥ 540 يتطلب الوقوف على 3-4 م من الكاميرا بإمالة خفيفة، والكاميرا العالية تعطي شخصية صغيرة (street_high = 89px) فهي لقطة تأسيس لا لقطة تمثيل.

## 2026-12-18 (اليوم 8): nature3d.py
- نجح: لوحات طبيعة 3D بأداة جديدة `pipeline/nature3d.py` (غابة/شاطئ غروب + شفق): toon بثلاث درجات (ظل/ضوء/حافة ذهبية)، Freestyle مع استثناء مجموعة `nofs` (أرض، بحر، غيوم، خلفيات بعيدة)، بحر emission + Glossy مع مصباح شمس فيظهر عمود انعكاس الشمس صحيحًا لكل كاميرا، والسماء للكاميرا فقط (Is Camera Ray) كي لا يعكسها البحر.
- أشعة الشمس بين الأشجار طبقة 2D بعد التصيير بإسقاط الكاميرا الحقيقي (screen) بدل مستويات شفافة، لأن الأسطح الشفافة تحجب خطوط Freestyle.
- العمّال يأخذون المهام بقفل ملف (O_EXCL) بدل التقسيم الثابت، واللوحات 4K أولًا كي لا تتأخر في النهاية.
- أمر: `python3 video-team/pipeline/nature3d.py --out <plates> --jobs 4 --sheet <check.png>`؛ إعادة جزئية: `--plates rock,beach_low --no-dolly` (layout وtiming بالدمج).
- القاعدة: في المحادثة المحدودة بعدد الاستدعاءات لا تشغّل أمر انتظار منفصل للمهمة الخلفية؛ إشعار الانتهاء يصل وحده.

## 2026-12-19 (اليوم 9): interior3d.py
- نجح: أداة جديدة `pipeline/interior3d.py` لأربع بيئات داخلية (مطبخ، معيشة، ممر، شرفة غروب) و12 لوحة 1080p في 298.9 ث جدارًا (4 عمّال، 16 عينة). الجدار شبكة واحدة بفتحة النافذة/الباب (`wallgrid`) فلا يرسم Freestyle خطوطًا على درزات القطع؛ بقع شمس النافذة مضلعات مسطحة في nofs بنفس خامة الأرض (`texw` بإحداثيات Object للكائن عند الأصل) مضروبة بلون دافئ، وطبقة ثانية فوق السجادة؛ وأشعة النافذة 2D بغلاف محدب لزوايا النافذة وبقعتها بعد الإسقاط. ظلال قضبان الدرابزين في الشرفة مضلعات بإسقاط كل قضيب على الأرض باتجاه الشمس. الدخان cel بدرجتين: قناع دوائر مسقطة ثم blur ثم point بثلاث عتبات، و`Image.composite(لون_الدخان, الصورة, القناع)`.
- فشل: حلقة لا تنتهي في رسم أفق المدينة (`x = x1 - 1` حين x1 = W) أضاعت 9 دقائق انتظار؛ و`box(...)` مركزه في منتصف الإحداثيات فتغيير `o.location` بعده يزيح الجسم (كاد يدفن مقاعد الشرفة).
- أمر: `python3 video-team/pipeline/interior3d.py --out <plates> --jobs 4 --sheet <check.png>`؛ إعادة جزئية `--plates oven,counter_mess` (layout وtiming بالدمج). بعد كل بناء يُطبع `buried=[...]` (أجسام غير nofs تحت z=0).
- القاعدة: كل حلقة `while x < W` في رسم PIL تحتاج `break` صريحًا عند الحافة، وجرّب دوال الرسم وحدها (أقل من ثانية) قبل تشغيل العمّال؛ ولا تحرّك كائنًا مبنيًا بإحداثيات مطلقة عبر location، ابنِه حول الأصل.

## 2026-12-20 (day 10): station3d.py
- Worked: a new tool `pipeline/station3d.py` (module + airlock, control room, moon surface) borrows functions from interior3d.py/nature3d.py with `ast` (copies the function definitions and exec's them into this module's globals, so they see its ROOMS/ST/sc without running the other module's argparse). 13 plates at 1080p in 97.8 s wall time (mean 24.9 s per plate), 3× faster than day 9 because the scene is simpler.
- Sky: a pure black world (0,0,0) in Blender, then stars and Earth in post only on the mask of pixels with L ≤ 6, `Image.composite(layer, image, mask)`. Keep every material above about #141414 (switched-off screens #121a1d) so stars never appear on it. Earth's shadow side = its own colour × 0.7.
- Colour (mandate 4): sh = lit × 0.7 with the same tint in ROOMS (station cool blue-green, alarm red, surface grey). Walls are texw in nofs with ribs/rails that carry the lines (seams between pieces get no stray lines).
- Failed: `nature3d.rock` needs a module-level `noise` (NameError), so a local fallback `myrock` was used. Borrowed functions must be checked for their global dependencies before borrowing them.
- Remaining: the alarm beacon glow close to the camera (right wall) shows as a wide red band on the right edge of module_wide_alarm/control_wide_alarm; the fix is to cap rp in post's glows.
- Command: `python3 video-team/pipeline/station3d.py --out <plates> --jobs 4 --sheet <check.png>`; `--test` (25%, 4 samples) takes 8 s and catches errors; partial runs with `--plates a,b`.
- Rule: state versions (alarm/broken) inherit seats and layout from their base plate through cfg_of (same camera), so the script can seat a character on them without a re-render.
