@echo off
chcp 65001 >nul
rem 双击启动求职投递看板（Windows）。关闭这个窗口即停止。
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 server.py
  goto end
)
python --version >nul 2>nul
if %errorlevel%==0 (
  python server.py
  goto end
)
echo 没有找到 Python 3。
echo 请到 https://www.python.org/downloads/ 安装，安装时勾选 "Add python.exe to PATH"，然后再双击这个文件。
:end
pause
