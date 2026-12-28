@echo off
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto RUN

echo 가상환경이 없어 초기 설치를 진행합니다...
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt

:RUN
start "" ".venv\Scripts\pythonw.exe" main.py
