#!/bin/bash
# 生成「知识库问答 Agent」项目（课程 1 起点：只有语料）
# 用法：bash scripts/01-init.sh [目标目录]   默认 ~/Documents/AI/dongshou/ragqa
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)/assets/ragqa/v0"
DST="${1:-$HOME/Documents/AI/dongshou/ragqa}"
mkdir -p "$DST"
cp -R "$SRC"/. "$DST"/
echo "项目已生成：$DST"
find "$DST" -type f | sed "s|$DST/||" | sort
