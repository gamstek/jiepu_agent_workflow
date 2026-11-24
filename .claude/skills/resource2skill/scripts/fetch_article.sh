#!/bin/bash
# 文章资源采集（Jina Reader），带"抓到导航壳"检测
# 用法: fetch_article.sh <url> <outfile.md>
set -euo pipefail
URL="$1"; OUT="$2"
curl -s "https://r.jina.ai/$URL" --max-time 60 -o "$OUT"
SIZE=$(wc -c < "$OUT")
if [ "$SIZE" -lt 5000 ]; then
  echo "WARN: 仅 ${SIZE}B——很可能是 JS 站导航壳或 404，需换源或换抓取方式" >&2
  exit 2
fi
echo "OK ${SIZE}B → $OUT"
