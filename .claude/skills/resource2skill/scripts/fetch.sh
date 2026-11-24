#!/bin/bash
# 视频资源采集：下载 + 字幕(缺则 whisper) + 联络表抽帧
# 用法: fetch.sh <youtube_url> <outdir> [whisper语言,默认Chinese]
# （长任务，调用方负责放后台；B站视频不要用本脚本，用 bili-cli）
set -euo pipefail
URL="$1"; OUT="$2"; WLANG="${3:-Chinese}"
mkdir -p "$OUT" && cd "$OUT"

# 1. 下载 ≤720p + 尝试中英字幕
yt-dlp -f "bv*[height<=720]+ba/b[height<=720]/b" \
  --write-sub --write-auto-sub --sub-lang "zh.*,en" --sub-format vtt \
  -o "video.%(ext)s" --no-progress "$URL"
VF=$(ls video.mkv video.mp4 video.webm 2>/dev/null | head -1)

# 2. 无字幕 → whisper medium（M 系列约 0.5–1x 视频时长）
if ! ls video.*.vtt >/dev/null 2>&1; then
  ffmpeg -loglevel error -y -i "$VF" -vn -ar 16000 -ac 1 audio.wav
  whisper audio.wav --model medium --language "$WLANG" \
    --output_format txt --output_dir . --fp16 False
fi

# 3. 联络表：按时长自适应 fps，目标 ~50 帧，5x5 拼图
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$VF" | cut -d. -f1)
INTERVAL=$(( DUR / 50 )); [ "$INTERVAL" -lt 5 ] && INTERVAL=5
SHEETS=$(( (DUR / INTERVAL + 24) / 25 ))
mkdir -p frames
ffmpeg -loglevel error -y -i "$VF" \
  -vf "fps=1/$INTERVAL,scale=480:-1,tile=5x5" -frames:v "$SHEETS" frames/sheet%d.jpg

echo "FETCH_DONE dur=${DUR}s interval=${INTERVAL}s sheets=${SHEETS}"
echo "提示: 关键数值帧用  ffmpeg -ss <秒> -i $VF -frames:v 1 keyframes/t<秒>.png  抽全分辨率单帧"
