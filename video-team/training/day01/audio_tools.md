# جرد أدوات الصوت والموسيقى وأسعارها - اليوم 1

- **التاريخ:** 2026-12-13
- **المُعِدّ:** video-audio
- **طريقة العمل:** استعلامات مجانية فقط (قوائم نماذج، `quoteOnly`، `estimate_audio_cost`، بحث في المكتبات، الرصيد). **عدد طلبات الصرف = 0.**
- كل استجابة من vidIQ أعادت `_credits.used: 0`؛ وأداة `estimate_audio_cost` في Higgsfield "لا ترسل أي مهمة" بنص وصفها.
- **تنبيه:** رصيد vidIQ وحدة مختلفة عن رصيد Higgsfield؛ لا تقارن الرقمين مباشرة.

## الرصيد الحالي (استعلام مجاني)
| المنصة | الرصيد | ملاحظة |
|---|---|---|
| vidIQ | **3 credits** (من 150 متجددة، تتجدد 2026-12-22) | لا يكفي لأي موسيقى (25+) ولا لتعليق ألف حرف (28). المتاح الآن مؤثرات قصيرة فقط |
| Higgsfield | **9.91 credits** (خطة free) | يكفي تجارب TTS قصيرة أو موسيقى حتى ~60 ث بـ ElevenLabs Music v2.5 |

## الجدول
| الأداة | النوع | السعر / الوحدة | طريقة الحصول على السعر | التاريخ | ملاحظات |
|---|---|---|---|---|---|
| vidIQ `vidiq_audio_generate` (Lyria 3 Pro، الافتراضي) | موسيقى | **25 credits / مقطع** (10-180 ث) | `vidiq_generation_models_list mediaType=audio` | 2026-12-13 | الطول هدف تقريبي. لا يوجد `quoteOnly` في أداة التوليد نفسها |
| vidIQ `vidiq_audio_generate` (MiniMax Music 2.6) | موسيقى/أغنية | **40 credits / مقطع** | نفس القائمة | 2026-12-13 | يختار طوله بنفسه؛ غير مناسب لطول محدد |
| vidIQ `vidiq_generate_music` (قديم) | موسيقى | 25 credits / مقطع | وصف الأداة | 2026-12-13 | Legacy، نفس Lyria. استخدم `vidiq_audio_generate` |
| vidIQ `vidiq_voiceover_generate` | تعليق صوتي (ElevenLabs) | **حتى 28 credits / كل 1000 حرف أو جزء منها**؛ الحوار: 1 credit / 100 حرف | وصف الأداة (لا يوجد `quoteOnly`) | 2026-12-13 | `scriptLines` تُحسب على مجموع الأحرف (حتى 50 سطرًا = مشهد لكل سطر). تقدير لـ 10 دقائق (~8000 حرف عربي): ≤ ~224-252 credits |
| vidIQ `vidiq_voiceover_list_voices` | قائمة أصوات | **مجاني** (0) | استدعاء مباشر | 2026-12-13 | 4 أصوات عربية أصلية: Sara (أنثى، فصحى)، Mazen Lawand (ذكر، فصحى، إعلاني)، Haytham (ذكر، مصري)، Ghizlane (أنثى، فصحى، هادئة) |
| vidIQ `vidiq_sound_effect_generate` | مؤثرات مولّدة | **2 credits / كل 3 ث بدأت، لكل مؤثر** | `quoteOnly: true` (عرض: whoosh 2 ث + جو 10 ث = **10 credits**) | 2026-12-13 | المؤثر المولّد لا يُنزَّل؛ يُستخدم داخل `vidiq_compose` فقط (`sfx://id`) |
| vidIQ `vidiq_sound_effect_search` | مكتبة مؤثرات جاهزة | **مجاني** (0) | استدعاء مباشر | 2026-12-13 | whoosh وclick جيدة؛ "riser" ضعيفة (أعاد نتيجة غير مناسبة). روابط WAV عند `includeAudioUrls` تنتهي بعد ساعات |
| Higgsfield `text2speech_v2` (variant elevenlabs) | تعليق صوتي | **0.3 credits / 59 حرفًا؛ 1.2 / 359 حرفًا** (≈ 0.33 / 100 حرف، حد أدنى 0.3) | `estimate_audio_cost` | 2026-12-13 | تقدير لـ 10 دقائق (~8000 حرف): ≈ 27 credits. يدعم أيضًا minimax / seed_speech / vibe_voice / cozy_voice |
| Higgsfield `seed_audio` (الافتراضي للكلام) | تعليق صوتي | **0.4 credits / 59 حرفًا** | `estimate_audio_cost` | 2026-12-13 | WAV حتى 48kHz (`sample_rate: 48000`)، يتحكم بالسرعة والطبقة |
| Higgsfield `elevenlabs_v4_turbo` | تعليق صوتي (صوت واحد) | **0.3 credits / 59 حرفًا** | `estimate_audio_cost` | 2026-12-13 | حتى 10000 حرف في الطلب. `elevenlabs_v4` يدعم حتى 10 أصوات (حوار) - لم يُسعَّر |
| Higgsfield `elevenlabs_music_v2_5` | موسيقى | **0.145 credits / ثانية** (15 ث = 2.18؛ 60 ث = 8.72) | `estimate_audio_cost` | 2026-12-13 | طول محدد 3-600 ث، `force_instrumental`. أفضل خيار لطول دقيق |
| Higgsfield `elevenlabs_music_v2` | موسيقى | **0.064 credits / ثانية** (15 ث = 0.96) | `estimate_audio_cost` | 2026-12-13 | أرخص بـ 2.3 مرة من v2.5 |
| Higgsfield `list_voices` | قائمة أصوات | مجاني (استعلام) | استدعاء مباشر | 2026-12-13 | أصوات preset بأسماء إنجليزية؛ اللغة غير مذكورة في القائمة، تحتاج سماع المعاينة |
| Higgsfield `search_sound_effects` (Epidemic Sound) | بحث مؤثرات | البحث مجاني | استدعاء مباشر | 2026-12-13 | **سعر `preview`/`download_sound_effect` غير معروف بلا صرف** - لم يُجرَّب |
| Higgsfield `qwen_audio_tts`، `seed_audio_1_5`، `audio_dubbing` | كلام/دبلجة/فصل مسارات | **غير مُسعَّر اليوم** | - | 2026-12-13 | qwen لا يدعم العربية في `language`. seed_audio_1_5 يدعم ترجمة الفيديو إلى `ar` وفصل المسارات |
| Higgsfield `sonilo_music`، `mirelo_text_to_audio`، `inworld_text_to_speech` | - | - | - | 2026-12-13 | **لمسار الألعاب فقط** بنص الوصف؛ لا تُستخدم |
| Higgsfield `separate_stems`، `voice_change`، `create_voice` | معالجة/استنساخ | **السعر غير معروف بلا صرف** | - | 2026-12-13 | لم تُجرَّب. الاستنساخ يحتاج إذنًا صريحًا من صاحب الصوت |
| Adobe `media_enhance_speech` | تنظيف تسجيل الكلام | **السعر غير معروف بلا صرف** | - | 2026-12-13 | مفيد لتسجيل يسجّله المستخدم بنفسه. لم يُجرَّب |
| ffmpeg 6.1.1 (محلي) | توليد/معالجة/قياس | **مجاني** | - | 2026-12-13 | استُخدم لموسيقى اليوم كاملة |

## الخلاصة والتوصية
1. **أرخص تعليق صوتي:** Higgsfield `text2speech_v2`/`elevenlabs_v4_turbo` (~27 credits لـ 10 دقائق) مقابل vidIQ (≤ ~250 credits). لكن vidIQ يقدم أصواتًا عربية أصلية موصوفة؛ أصوات Higgsfield تحتاج سماعًا للتحقق من النطق العربي.
2. **أدق موسيقى طولًا:** Higgsfield ElevenLabs Music (طول بالثانية). vidIQ Lyria طوله تقريبي.
3. **المؤثرات:** ابدأ بمكتبة vidIQ المجانية، ثم التوليد (2/3ث) عند الحاجة.
4. **بلا ميزانية:** ffmpeg يكفي لموسيقى خلفية هادئة وقصيرة (كما اليوم)؛ ولفيديو 10 دقائق تحتاج تنويعًا أكثر أو موسيقى مولّدة مدفوعة.

## أمر ffmpeg المستخدم للموسيقى
السكربت الكامل القابل لإعادة التشغيل: `video-team/training/day01/audio/make_music.sh`.

```bash
# التشغيل الفعلي اليوم (المدة من vt.py estimate = 14.76 ث، مقرّبة لأعلى إلى 14.8؛ بدايات المشاهد مأخوذة من timeline.json)
bash video-team/training/day01/audio/make_music.sh 14.8 video-team/training/day01/audio/music.wav 0,3,5.92,8.84,11.76
```

جوهره ثلاث خطوات:
```bash
# 1) كل كورد ملف مستقل: باص + 4 أصوات sine بانحراف ±0.5Hz يسار/يمين + توافقي ثانٍ خافت + نغمة جرس تتلاشى exp(-2.2t)
ffmpeg -f lavfi -i "aevalsrc=exprs='<يسار>|<يمين>':s=48000:d=<طول>" \
  -af "afade=t=in:d=0.6:curve=qsin,afade=t=out:st=<طول-0.9>:d=0.9:curve=qsin" -c:a pcm_f32le cN.wav
# 2) المزج: كل كورد يبدأ مع مشهده، ثم تصفية وصدى وتلاشٍ عام
ffmpeg -i c1.wav ... -i c5.wav -filter_complex "[1:a]adelay=3000:all=1[b];...;[0:a][b][c][d][e]amix=inputs=5:duration=longest:normalize=0,\
highpass=f=40,lowpass=f=3200,aecho=0.9:0.6:170|340:0.25|0.15,atrim=0:14.8,afade=t=in:d=1.0:curve=qsin,afade=t=out:st=12.8:d=2.0:curve=qsin" raw.wav
# 3) معايرة: قياس input_i بـ loudnorm ثم كسب خطي ثابت إلى -20 LUFS، وإخراج WAV 24-bit
ffmpeg -i raw.wav -af "volume=<-20 - input_i>dB" -ar 48000 -ac 2 -c:a pcm_s24le music.wav
```

## نتيجة الفحص (`audio/music.wav`)
| المعيار | المطلوب | النتيجة |
|---|---|---|
| الصيغة | WAV، 48000 Hz، ستيريو | pcm_s24le، 48000 Hz، stereo - ناجح |
| الطول | مجموع `estimate` مقربًا لأعلى (14.76 ← 14.8) ±0.2 | **14.800 ث** - ناجح |
| التلاشي | دخول ~1 ث، خروج ~2 ث | 1.0 ث / 2.0 ث (qsin) - ناجح |
| الصمت | لا مقطع > 1 ث تحت -45 dB قبل آخر 3 ث | `silencedetect=n=-45dB:d=1`: **0 مقاطع** - ناجح |
| الجهارة | -24 إلى -18 LUFS | **-20.0 LUFS** (loudnorm) / -19.9 (ebur128)، LRA 1.0-1.5 LU - ناجح |
| الذروة | ≤ -3 dBTP | **-9.1 dBTP** - ناجح |
| الثبات | بلا قفزات | الجهارة اللحظية بين 1.2 و12.5 ث: من -20.8 إلى -17.8 LUFS (مدى 3 dB) - ناجح |
| الطيف | بلا طنين حاد | الطاقة كلها تحت ~800 Hz (صورة الطيف فُحصت)؛ lowpass 3200 Hz - ناجح |
| محاكاة vt.py | volume 0.8 ثم loudnorm -14 | المدخل -21.9 LUFS / -11.0 dBTP ← المخرج -14 LUFS بذروة متوقعة ≈ -3.1 dBTP (أقل من -1.5، يبقى خطيًا) - ناجح |
