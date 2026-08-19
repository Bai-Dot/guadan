@echo off
setlocal
cd /d %~dp0engine
set PYTHONPATH=%~dp0engine

echo Freeing port 8765 if occupied...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8765" ^| findstr "LISTENING"') do (
  echo Killing PID %%p
  taskkill /PID %%p /F >nul 2>&1
)

echo Starting guadan engine on ws://127.0.0.1:8765
echo Offline mock: set GUADAN_MOCK=1 before running
python main.py
pause
