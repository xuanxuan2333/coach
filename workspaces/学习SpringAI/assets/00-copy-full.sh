#!/usr/bin/env bash
# 全量复制版：把参考实现完整复制成一个新项目（不覆盖你手动版的项目）
set -e

SRC="$HOME/Documents/AI/dongshou/spring-ai-idea-lab"
DST="$HOME/Documents/AI/dongshou/spring-ai-idea-full"

if [ ! -d "$SRC" ]; then
  echo "找不到参考项目：$SRC" >&2
  exit 1
fi

mkdir -p "$DST"
rsync -a --delete \
  --exclude target \
  --exclude .idea \
  --exclude .git \
  "$SRC/" "$DST/"

echo "已复制到：$DST"
echo "包含：pom.xml、src/main/java、src/main/resources"
