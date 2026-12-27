@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 幼雅 · 一键配置

echo.
echo  幼雅 一键配置 —— 不用懂环境变量、不用改配置文件，这里全自动。
echo  它会先看这台机器缺什么，能修的直接修（只动当前用户和本目录，随时可撤）。
echo.

set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY (where py >nul 2>&1 && set "PY=py -3")
if not defined PY goto nopython

%PY% -c "import sys; raise SystemExit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if errorlevel 1 goto oldver

%PY% -m zwyy 环境 --修
set "结果=%errorlevel%"

echo.
if "%结果%"=="0" (
    echo  都修好了。双击桌面「幼雅 IDE」直接写代码，或者双击 幼雅.bat 进终端。
) else (
    echo  上面还标着「缺」的那几项，照它下面那句「怎么办」做一次就好。
    echo  实在搞不定：把这一屏截图发给我，我照着看。
)
echo.
pause
exit /b %结果%

:nopython
echo  [!] 这台机器上没找到 Python 3.9+，幼雅 暂时跑不起来。
echo.
echo  照这四步做，三分钟：
echo    1. 弹出的网页里点那个黄色的 Download Python 3.x 按钮
echo    2. 安装界面最下面勾上 "Add python.exe to PATH" —— 这一步千万别漏
echo    3. 一路 Next 装完
echo    4. 回来再双击一次 一键配置.bat
echo.
echo  已经装了只是没勾 PATH：重装一遍，记得勾那一下。
echo.
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:oldver
echo  [!] Python 版本太老，幼雅 要 3.9 或更新。你现在是：
%PY% -V
echo.
echo      去 https://www.python.org/downloads/ 装个新的，装的时候勾上 "Add python.exe to PATH"。
echo      装完回来再双击 一键配置.bat。
echo.
start "" "https://www.python.org/downloads/"
pause
exit /b 1
