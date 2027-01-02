#!/bin/bash
# 生成「知识库问答 Agent」项目（课程 5 起点：课程 4 完成态，已有 Agentic RAG）
# 用法：bash scripts/05-init.sh [目标目录]   默认 ~/Documents/AI/dongshou/ragqa
# 只覆盖/补齐文件，不删多余文件、不动 .git，已有的提交历史保留。
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)/assets/ragqa/v4"
DST="${1:-$HOME/Documents/AI/dongshou/ragqa}"
mkdir -p "$DST"
cp -R "$SRC"/. "$DST"/
echo "项目已同步到课程 5 起点：$DST"
find "$DST" -type f -not -path "*/.git/*" | sed "s|$DST/||" | sort
