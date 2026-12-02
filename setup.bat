@echo off
REM One-time setup for Satyam Video Studio (Windows)
where ffmpeg >nul 2>nul || (
  echo Installing ffmpeg...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  echo Close this window and open a new one so ffmpeg is found, then run setup.bat again.
  pause
  exit /b
)
python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist studio_config.json copy studio_config.example.json studio_config.json >nul
echo.
echo Add your own avatar (assets\avatar) and voice sample (assets\voice): see README "First-time setup".
echo Setup done. To make a video:
echo   1. Start your Chatterbox voice app (http://127.0.0.1:7860)
echo   2. Drag a project .json file onto make.bat
pause
