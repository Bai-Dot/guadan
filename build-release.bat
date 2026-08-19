@echo off
chcp 65001 >nul
set ROOT=%~dp0
cd /d "%ROOT%"

REM Speed up downloads in CN networks
set ELECTRON_MIRROR=https://npmmirror.com/mirrors/electron/
set ELECTRON_BUILDER_BINARIES_MIRROR=https://npmmirror.com/mirrors/electron-builder-binaries/

echo ========================================
echo   挂单助手 — 一键封装 Windows 软件
echo ========================================
echo.

echo [A] Build Python engine...
call "%ROOT%engine\build_engine.bat"
if errorlevel 1 (
  echo Engine build FAILED
  exit /b 1
)

echo.
echo [B] Install desktop deps + electron-builder...
cd /d "%ROOT%desktop"
call npm install
if errorlevel 1 exit /b 1

echo.
echo [C] Build Electron installer...
call npm run dist
if errorlevel 1 (
  echo Electron build FAILED
  exit /b 1
)

echo.
echo ========================================
echo   完成！安装包在:
echo   %ROOT%desktop\release\
echo   - Guadan-*-portable.exe  （免安装便携版）
echo   - Guadan-Setup-*.exe     （NSIS 安装包）
echo ========================================
explorer "%ROOT%desktop\release"
exit /b 0
