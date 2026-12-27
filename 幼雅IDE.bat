@echo off
rem 幼雅：gcc 路径（一键配置写的）
if exist "D:\dev\msys64\ucrt64\bin\gcc.exe" set "PATH=%PATH%;D:\dev\msys64\ucrt64\bin"

chcp 65001 >nul
cd /d "%~dp0"
title 幼雅 IDE

set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY (where py >nul 2>&1 && set "PY=py -3")
if not defined PY goto nopython

%PY% -u "IDE\幼雅IDE.pyw" %*
if errorlevel 1 goto boom
exit /b 0

:nopython
echo  [!] 没找到 Python 3.9+，IDE 起不来。
echo      双击 一键配置.bat，它会一步步告诉你怎么装。
echo      只想跑程序不要界面：双击 幼雅.bat。
echo.
pause
exit /b 1

:boom
echo.
echo  IDE 没能起来。最常见就两条：
echo    · 这个 Python 没装 tkinter  → 重装 Python 时勾上 "tcl/tk and IDLE"
echo    · Python 版本太老           → 装 3.9 以上
echo  不确定是哪种：双击 一键配置.bat，它会直接告诉你。
echo.
pause
exit /b 1
