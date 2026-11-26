#!/bin/bash
# 双击我就能启动「陪练」。第一次会编译两个几十行的小工具（用系统自带 clang）。
cd "$(dirname "$0")" || exit 1

pick_python() {
  local candidate
  for candidate in "$(command -v python3)" \
                   /opt/homebrew/bin/python3 \
                   /usr/local/bin/python3 \
                   /usr/bin/python3; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
      if "$candidate" -c "import tkinter" >/dev/null 2>&1; then
        echo "$candidate"
        return 0
      fi
    fi
  done
  return 1
}

PY="$(pick_python)"
if [ -z "$PY" ]; then
  echo "没找到带 tkinter 的 python3。"
  echo "装了 Homebrew 的话：brew install python-tk"
  echo "或者用 conda：conda install tk"
  echo
  read -r -p "按回车关闭…"
  exit 1
fi

echo "启动陪练（$PY）…"
exec "$PY" app.py
