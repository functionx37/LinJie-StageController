@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "dist\LinJie-StageController\LinJie-StageController.exe" (
    start "" "%~dp0dist\LinJie-StageController\LinJie-StageController.exe"
    exit /b 0
)
where uv >nul 2>nul
if errorlevel 1 (
    echo 未找到打包软件或 uv。请使用完整的 Windows 软件包，或安装 uv 后从源码启动。
    pause
    exit /b 1
)
uv run --locked python desktop.py
if errorlevel 1 pause
