@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/3] Install PyInstaller + engine deps...
python -m pip install -q -r requirements.txt pyinstaller
if errorlevel 1 exit /b 1

echo [2/3] Build guadan-engine (onedir)...
python -m PyInstaller --noconfirm --clean guadan_engine.spec
if errorlevel 1 exit /b 1

echo [3/3] Install Playwright Chromium into dist\guadan-engine\ms-playwright ...
set PLAYWRIGHT_BROWSERS_PATH=%~dp0dist\guadan-engine\ms-playwright
if not defined PLAYWRIGHT_DOWNLOAD_HOST set PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright/

dir /b /ad "%PLAYWRIGHT_BROWSERS_PATH%\chromium-*" >nul 2>&1
if not errorlevel 1 (
  echo Chromium already present, skip download.
) else (
  python -m playwright install chromium
  if errorlevel 1 exit /b 1
)

if exist "dist\guadan-engine\data\credentials.json" (
  del /F /Q "dist\guadan-engine\data\credentials.json" >nul 2>&1
)
if not exist "dist\guadan-engine\data" mkdir "dist\guadan-engine\data"

echo.
echo Engine package ready:
echo   %~dp0dist\guadan-engine\guadan-engine.exe
exit /b 0
