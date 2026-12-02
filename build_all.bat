@echo off
REM Build everything for one or more projects (drag several project files onto this file).
REM Forge and the voice app are started and closed automatically.
cd /d "%~dp0"
if "%~1"=="" (
  echo Drag project .json files onto build_all.bat, or run: build_all.bat projects\queue\*.json
  pause
  exit /b
)
call .venv\Scripts\activate
python build_all.py %*
pause
