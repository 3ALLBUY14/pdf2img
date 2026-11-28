@echo off
setlocal
cd /d "%~dp0"
title PDF 批量转图片

python --version >nul 2>&1
if errorlevel 1 goto nopython

python launcher.py
if errorlevel 1 pause
exit /b 0

:nopython
echo [X] 未检测到 Python。
echo.
echo     请先安装官方 Python 3.9 或更高版本：
echo     https://www.python.org/downloads/
echo     安装时务必勾选 "Add python.exe to PATH"
echo.
pause
exit /b 1
