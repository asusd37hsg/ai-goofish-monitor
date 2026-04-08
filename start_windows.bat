@echo off
setlocal
title AI Goofish Monitor
cd /d "%~dp0"
call "D:\Users\LLY\miniforge3\condabin\conda.bat" activate ai-goofish-monitor
if errorlevel 1 (
  echo [ERROR] Failed to activate conda env: ai-goofish-monitor
  pause
  exit /b 1
)
python -m src.app
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
  echo.
  echo [ERROR] Application exited with code %EXIT_CODE%.
  pause
)
exit /b %EXIT_CODE%
