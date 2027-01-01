@echo off
cd /d "%~dp0"
python -m pip install -U "yt-dlp[default]" deno imageio-ffmpeg
python server.py
pause
