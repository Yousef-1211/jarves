# دفتر خبرة: مهندس الصوت والموشن

هذا الملف هو ذاكرة العميل بين الجلسات. يبدأ فارغًا (من الصفر) ويُكتب فيه بعد كل يوم تدريب ومشروع،
بالصيغة الموجودة في `standards.md`. يُقرأ كاملًا قبل أي مهمة.

## القواعد المعتمدة
(تُرحَّل إلى هنا القواعد التي ثبتت صحتها في أكثر من مهمة)

## السجل اليومي

## 2026-12-13 - اليوم 1 (التعرّف على الأدوات)
- نجح: موسيقى خلفية تركيبية كاملة بـ ffmpeg وحده (`aevalsrc` + `amix` + `aecho` + `lowpass`) في سكربت قابل لإعادة التشغيل (`training/day01/audio/make_music.sh`): 14.8 ث، -20.0 LUFS، -9.1 dBTP، صفر صمت. ربط كل كورد ببداية مشهده (من `timeline.json`) يجعل تغيّر الموسيقى يتزامن مع القطع.
- نجح: جرد الأسعار بـ 16 استعلامًا مجانيًا، صفر صرف. أسعار Higgsfield تُستخرج بدقة من `estimate_audio_cost`؛ vidIQ من `generation_models_list` و`quoteOnly` (المؤثرات فقط).
- فشل/حدود: `vidiq_voiceover_generate` و`vidiq_audio_generate` بلا `quoteOnly`؛ السعر من الوصف فقط. سعر تنزيل مؤثرات Epidemic في Higgsfield و`separate_stems`/`voice_change`/Adobe `media_enhance_speech` غير معروف بلا صرف. مكتبة مؤثرات vidIQ ضعيفة في "riser".
- فشل: أول تشغيل قسّم الكوردات بالتساوي (المدة ÷ 5) فلم تتطابق مع حدود المشاهد الفعلية (2.92 ث لا 3)؛ صُحّح بتمرير بدايات المشاهد.
- قاعدة جديدة: طول الموسيقى = مجموع `scene_duration` الدقيق (لا الرقم المقرب في جدول `estimate`) مقربًا لأعلى إلى 0.1 ث. vt.py يكرر الموسيقى (`-stream_loop -1`) إن قصرت، فالأقصر = إعادة بداية مسموعة.
- قاعدة جديدة: موسيقى vt.py تُرفع بـ loudnorm خطيًا إلى -14؛ لتبقى خطية يجب: ذروة_الموسيقى + 20·log10(volume) + (−14 − جهارتها بعد volume) ≤ −1.5. عمليًا: معامل القمة (TP − I) ≤ ~12 dB. الوسائد (pads) التركيبية ≈ 11 dB.
- قاعدة جديدة: تحقق من الرصيد (مجاني) قبل اقتراح أي توليد: vidIQ 3 credits فقط اليوم (يتجدد 2026-12-22)، Higgsfield 9.91.

### ورقة غش: أدوات الصوت وأسعارها (2026-12-13)
| الأداة | للماذا | السعر | عرض السعر بلا صرف |
|---|---|---|---|
| Higgsfield `text2speech_v2` / `elevenlabs_v4_turbo` | تعليق | ≈ 0.33 cr / 100 حرف (حد أدنى 0.3) | `estimate_audio_cost` |
| Higgsfield `seed_audio` | تعليق، WAV 48k | 0.4 cr / 59 حرفًا | `estimate_audio_cost` |
| vidIQ `vidiq_voiceover_generate` | تعليق بأصوات عربية أصلية (Sara، Mazen، Haytham، Ghizlane) | ≤ 28 cr / 1000 حرف | لا؛ من الوصف |
| Higgsfield `elevenlabs_music_v2` / `v2_5` | موسيقى بطول دقيق | 0.064 / 0.145 cr للثانية | `estimate_audio_cost` |
| vidIQ `vidiq_audio_generate` | موسيقى (Lyria 25 cr، MiniMax 40 cr) | لكل مقطع | `generation_models_list mediaType=audio` |
| vidIQ `vidiq_sound_effect_search` | مؤثرات جاهزة | مجاني | - |
| vidIQ `vidiq_sound_effect_generate` | مؤثرات مولّدة (داخل compose فقط) | 2 cr / 3 ث لكل مؤثر | `quoteOnly: true` |
| Higgsfield `search_sound_effects` | بحث Epidemic | البحث مجاني؛ التنزيل غير معروف | - |
| ممنوع | `sonilo_music`، `mirelo_text_to_audio`، `inworld_text_to_speech` | لمسار الألعاب فقط | - |
- Arabic ≈ 6 أحرف/كلمة مع المسافة: 10 دقائق (~1350 كلمة) ≈ 8000 حرف.

### ورقة غش: ffmpeg للصوت
```bash
# قياس شامل: الجهارة المتكاملة والذروة الحقيقية وLRA
ffmpeg -hide_banner -nostats -i x.wav -af ebur128=peak=true -f null - 2>&1 | grep -A20 Summary
ffmpeg -hide_banner -nostats -i x.wav -af loudnorm=print_format=json -f null - 2>&1 | tail -12
# الذروة والمتوسط السريع
ffmpeg -i x.wav -af volumedetect -f null - 2>&1 | grep -E "mean|max"
# الصمت (عتبة qa في vt.py: -45dB لمدة 3 ث؛ معيار الموسيقى: 1 ث)
ffmpeg -i x.wav -af silencedetect=n=-45dB:d=1 -f null - 2>&1 | grep silence
# الجهارة اللحظية عبر الزمن (للتحقق من الثبات)
ffmpeg -i x.wav -af ebur128=metadata=1,ametadata=print:key=lavfi.r128.M:file=m.txt -f null -
# صورة الطيف والموجة (افتحها وانظر)
ffmpeg -i x.wav -lavfi "showspectrumpic=s=1200x400:legend=1:scale=log:fscale=log" spec.png
ffmpeg -i x.wav -lavfi "showwavespic=s=1200x240:split_channels=1" wave.png
# تحويل تعليق إلى WAV 48k ستيريو + قص الصمت من البداية والنهاية
ffmpeg -i in.mp3 -af "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse" -ar 48000 -ac 2 out.wav
# تطبيع خطي بلا ضغط: قِس input_i ثم volume=(الهدف - input_i)dB
ffmpeg -i raw.wav -af "volume=-0.1dB" -ar 48000 -ac 2 -c:a pcm_s24le out.wav
# نغمة تركيبية (ستيريو، يسار|يمين)
ffmpeg -f lavfi -i "aevalsrc=exprs='0.1*sin(2*PI*220*t)|0.1*sin(2*PI*220.5*t)':s=48000:d=3" t.wav
# وضع مقطع عند زمن محدد ثم مزج بلا تخفيض تلقائي للمستوى
ffmpeg -i a.wav -i b.wav -filter_complex "[1:a]adelay=3000:all=1[b];[0:a][b]amix=inputs=2:duration=longest:normalize=0" mix.wav
# محاكاة مزج vt.py للموسيقى قبل التسليم
ffmpeg -i music.wav -af "volume=0.8,loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json" -f null - 2>&1 | tail -12
```
- مزالق: `amix` يقسم المستوى على عدد المدخلات ما لم تضع `normalize=0`. `afade curve=qsin` أنعم من الخطي. `aevalsrc` يحتاج `exprs` بالفاصل `|` لكل قناة. WAV بـ `pcm_f32le` للملفات الوسيطة لتجنب التشبع قبل المعايرة.

## 2026-12-13 - اليوم 3 (الموشن، وضع اقتصادي)
- نجح: `pipeline/motion.py` عام (6 قوالب: counter_slide، pulse_progress، fill_bar، pulse_all_slide، title، words) يقرأ المشهد من timeline (`--timeline --scene`) ويضخ إطارات Pillow خامًا rgb24 إلى ffmpeg عبر stdin: 4 مقاطع 1080p في 25 ث، صفر PNG وسيط وصفر صرف؛ خلفية s_base.png من المصمم.
- حذر: تلوين الكلمة المفتاحية يقسم السطر إلى مقاطع تُشكَّل منفصلة وتُرصّ يمينًا←يسارًا، فيصح فقط إن وقعت حدودها على مسافة (وإلا ينكسر الوصل العربي)؛ وresize لطبقة RGBA آمن (Pillow يضرب الألفا مسبقًا).
- قاعدة: كل حركة دالة في t عبر prog(t,start,dur) + ease_out تكعيبي للدخول وsin(πp) للنبض، والمدة = round(d×fps) إطارًا بالضبط (تحقق بـ ffprobe -count_frames)، وتنتهي الحركة قبل نهاية المشهد بـ ≥ 0.4 ث (انتقال vt.py).

## 2026-12-14 - اليوم 4 (أنميشن cut-out، وضع اقتصادي)
- نجح: `pipeline/anim.py` عام: هيكل أب→ابن بمصفوفات 3x3 + `Image.transform` AFFINE على مربع الجزء فقط (RGBa مضروب الألفا)، بارالاكس، zoom، fx (spark بمرساة على طرف السيف، flash، shake، slowmo، speedlines، text raqm، fades)، إخفاء جزء + prop؛ 8 لقطات 50 ث بـ 4 أنوية في ~1 د، صفر صرف.
- فشل/حذر: اصطلاحات المصمم والكاتب تعارضت (إشارة الزاوية، مستوى الأرض)، ومسافات الكاتب جعلت الشخصيتين تتراكبان؛ وإطار التلامس بوميض 0.9 أبيض بالكامل فلا يُقرأ.
- قاعدة: ثبّت في المحرّك حقلًا واحدًا للتحويل (`world_dy`، زوايا مطلقة للساقين، حصر الكاميرا داخل الخلفية) بدل تعديل الأرقام يدويًا، وصيّر أولًا بأجزاء مؤقتة ثم افحص اللوحة بالفن الحقيقي قبل الاعتماد؛ الوميض ≤ 0.6.

## 2026-12-14 - اليوم 5 (أنميشن أنمي، وضع اقتصادي)
- نجح: anim.py امتد بلا إعادة كتابة (face/swap، twos، bg_image للكلوز-أب، rain بطبقتين وطور مُكامَل للسرعة، speedbg، impact مقلوب+ثنائي اللون، glint/glow/bright، تدوير كاميرا dutch مع تكبير تغطية تلقائي، scale عمق للممثل)، و11 لقطة 60 ث بـ 4 أنوية وصفر صرف.
- حذر: الأرقام الحرجة (موضع كاغي عند طرف النصل، زاوية هبوط السيف، عين رين) تُحسب من الرِّغ الحقيقي في make_shots لا تُكتب يدويًا، والوميض مقصوص إلى 0.35 حتى لو طلب السيناريو أكثر.
- قاعدة: make_shots يطبع جداول الفحص (Δ الوركين، فجوة الجذعين، ثواني الثلث الأوسط) قبل التصيير، ولا تُكتفى بلقطات جانبية: لقطة عمق (scale) وdutch ومنخفضة على الأقل في كل فيلم.

## 2026-12-15 - اليوم 6 (أنميشن تعليمي بثلاث زوايا، وضع اقتصادي)
- نجح: anim.py امتد بلا إعادة كتابة (view لكل مجلد rig وتبديله بمفتاح خلف smear، talk كل 0.12 ث، squash sx/sy حول القدمين، s:<part> للتقصير المنظوري، layers/fg/bg_blur، fx chart RTL بأرقام هندية وعدّاد ونمو back 3٪، smear بإطار واحد مع حفظ ترتيب الطبقات، leaves، speedlines radial) و9 لقطات 45.0 ث بـ 4 أنوية في ~70 ث، الإطارات مطابقة، صفر صرف.
- فشل/حذر: أرقام السيناريو للسبورة (1100-2100، أساس 600) لا تطابق الفن (782-2098، أسفل 578) والقدمان على y 900 جعلتا هانا "واقفة على المقاعد" الأمامية (أعلاها 866)؛ وpoint_cam الأمامي يُقرأ "يد على الصدر" لا إشارة للعدسة.
- قاعدة: اقرأ layout.json وارسم كل شيء داخل مستطيلات الفن الحقيقية (لا إحداثيات الكاتب)، واجعل طبقة المقدمة تخفي الحذاء كاملًا (القدم ≥ أعلى المقاعد + 60) واكتب كاميرات اللقطات نسبةً للورك لتبقى ثابتة إن تغيّر.

## 2026-12-16 (اليوم 7 ب - الموشن، صرف 0)
- **ما نجح:** مكتبة أفعال في `pipeline/anim.py` (`act()`, `act_windows()`, `DES()`): كل فعل دالة وضعية (u, T) بزاوية المصمم، تُعيَّن 15 مرة/ث كمفاتيح خطية، فتتسلسل الأفعال `a+b` مع مزج 0.35 ث. دورة المشي تضبط الإيقاع والسعة من سرعة الأرض (الخطوة = 4·L·S·sin A) فلا تنزلق القدم. الـ prop يلتصق بنقطة grip على `Actor.point(hand, 0.45)`، والتسليم بين ممثلين ينزلق 0.35 ث بدل القفز. `make_shots.py` صيّر 44 لقطة (300 ث) في نحو 8 دقائق على 4 أنوية (0.1-0.4 ث للإطار).
- **ما فشل:** street_high بمعامل الجدول (89×0.35 = 31px) يُخفي الممثل، فأُضيف حد أدنى 80px. كايتو بلا منظر back فصار q34. لا وجه رمش مرسوم، فصُنع `head_blink.png` آليًا (عينا laugh + فم calm).
- **القاعدة:** اعمل لوحة تلامس من إطارات ثابتة (`--still`، 6 ث) قبل التصيير الكامل. لا تضرب char_h في scale نسبي إن كان الناتج < 80px. اكتب الزوايا بزاوية المصمم دائمًا ومرّرها عبر DES().
