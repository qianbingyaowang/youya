@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 幼雅 · 建桌面快捷方式

set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY (where py >nul 2>&1 && set "PY=py -3")
if not defined PY goto nopython

%PY% -u tools\make_shortcut.py %*
if errorlevel 1 (
    echo.
    echo  没建成。先双击 一键配置.bat 让它看一眼环境，再回来试。
)
echo.
pause
exit /b 0

:nopython
echo  [!] 没找到 Python 3.9+。
echo      双击 一键配置.bat，它会一步步告诉你怎么装。
echo.
pause
exit /b 1
