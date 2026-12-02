@echo off
REM Usage: make.bat projects\my_video.json   (or drag a project file onto make.bat)
cd /d "%~dp0"
if "%~1"=="" (
  echo Drag a project .json file onto make.bat, or run: make.bat projects\naruto_quiz.json
  pause
  exit /b
)
call .venv\Scripts\activate
python make_video.py "%~1"
pause
