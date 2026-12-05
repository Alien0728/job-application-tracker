#!/bin/zsh
# 双击启动求职投递看板（本地 SQLite 版）。关闭这个终端窗口即停止。
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 server.py
else
  echo "没有找到 python3。请先安装 Python 3（https://www.python.org/downloads/）。"
  read -k 1 "?按任意键关闭…"
fi
