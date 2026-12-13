#!/usr/bin/env bash
# موسيقى خلفية تركيبية محلية لليوم 1 - ffmpeg فقط، بلا أي عينة خارجية.
# الاستخدام: bash make_music.sh [المدة بالثواني، الافتراضي 15.0] [ملف الإخراج] [بدايات المشاهد مفصولة بفواصل، مثل 0,3,5.92,8.84,11.76]
# بدون بدايات المشاهد: تُقسم المدة على 5 كوردات متساوية.
# 5 كوردات (مشهد = كورد): Cadd9 - Am7 - Fmaj7 - G6 - Cmaj7
# كل صوت = موجتا sine بانحراف ±0.5 Hz بين اليسار واليمين (اتساع ستيريو ونبض ناعم) + باص + نغمة "جرس" خافتة عند بداية كل كورد.
set -euo pipefail
L=${1:-15.0}
OUT=${2:-"$(dirname "$0")/music.wav"}
TARGET_I=-20.0          # الجهارة المتكاملة المستهدفة (المقبول -24..-18)
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

STARTS=${3:-$(python3 -c "print(','.join(str(round(k*$L/5,4)) for k in range(5)))")}
IFS=, read -r S1 S2 S3 S4 S5 <<< "$STARTS"            # كل كورد يبدأ مع مشهده
len () { python3 -c "print(round($2-$1+0.9,4))"; }      # طول ملف الكورد = حتى بداية التالي + ذيل تداخل 0.9 ث

# pad(f): صوت كوردي بانحراف ±0.5Hz؛ bass(f); bell(f): نغمة تتلاشى أسيًّا
chord () { # $1=اسم $2=باص $3..$6=أصوات الكورد $7=نغمة الجرس $8=الطول
  local n=$1 b=$2 v1=$3 v2=$4 v3=$5 v4=$6 bl=$7 d=$8 L_ R_ v
  L_="0.16*sin(2*PI*$b*t)"; R_="$L_"
  for v in $v1 $v2 $v3 $v4; do
    L_="$L_+0.07*sin(2*PI*($v-0.5)*t)+0.02*sin(2*PI*2*$v*t)"
    R_="$R_+0.07*sin(2*PI*($v+0.5)*t)+0.02*sin(2*PI*2*$v*t)"
  done
  L_="$L_+0.05*sin(2*PI*$bl*t)*exp(-2.2*t)"; R_="$R_+0.05*sin(2*PI*$bl*(t-0.012))*exp(-2.2*t)"
  ffmpeg -hide_banner -loglevel error -y -f lavfi \
    -i "aevalsrc=exprs='$L_|$R_':s=48000:d=$d" \
    -af "afade=t=in:d=0.6:curve=qsin,afade=t=out:st=$(python3 -c "print(round($d-0.9,4))"):d=0.9:curve=qsin" \
    -c:a pcm_f32le "$TMP/$n.wav"
}
#          اسم  باص    أصوات الكورد                      جرس     طول
chord c1   65.41  130.81 196.00 293.66 329.63            523.25  $(len $S1 $S2)  # Cadd9
chord c2   110.00 220.00 261.63 329.63 392.00            659.25  $(len $S2 $S3)  # Am7
chord c3   87.31  174.61 220.00 261.63 329.63            440.00  $(len $S3 $S4)  # Fmaj7
chord c4   98.00  196.00 246.94 293.66 329.63            587.33  $(len $S4 $S5)  # G6
chord c5   65.41  130.81 196.00 246.94 329.63            493.88  $(python3 -c "print(round($L-$S5+0.5,4))")  # Cmaj7 حتى النهاية

ms () { python3 -c "print(int(round($1*1000)))"; }
MIX="[1:a]adelay=$(ms $S2):all=1[b];[2:a]adelay=$(ms $S3):all=1[c];[3:a]adelay=$(ms $S4):all=1[d];[4:a]adelay=$(ms $S5):all=1[e];\
[0:a][b][c][d][e]amix=inputs=5:duration=longest:normalize=0,\
highpass=f=40,lowpass=f=3200,aecho=0.9:0.6:170|340:0.25|0.15,\
atrim=0:$L,afade=t=in:d=1.0:curve=qsin,afade=t=out:st=$(python3 -c "print(round($L-2.0,4))"):d=2.0:curve=qsin"
ffmpeg -hide_banner -loglevel error -y -i "$TMP/c1.wav" -i "$TMP/c2.wav" -i "$TMP/c3.wav" -i "$TMP/c4.wav" -i "$TMP/c5.wav" \
  -filter_complex "$MIX" -c:a pcm_f32le "$TMP/raw.wav"

# معايرة الجهارة: قياس ثم كسب خطي ثابت (بلا ضغط ديناميكي) إلى TARGET_I
I=$(ffmpeg -hide_banner -nostats -i "$TMP/raw.wav" -af loudnorm=print_format=json -f null - 2>&1 | python3 -c "import sys,json;t=sys.stdin.read();print(json.loads(t[t.rindex('{'):t.rindex('}')+1])['input_i'])")
G=$(python3 -c "print(round($TARGET_I-($I),2))")
ffmpeg -hide_banner -loglevel error -y -i "$TMP/raw.wav" -af "volume=${G}dB" -ar 48000 -ac 2 -c:a pcm_s24le "$OUT"
echo "OK $OUT  L=${L}s  measured_raw_I=$I  gain=${G}dB"
