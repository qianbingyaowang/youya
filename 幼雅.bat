@echo off
rem 幼雅：gcc 路径（一键配置写的）
if exist "D:\dev\msys64\ucrt64\bin\gcc.exe" set "PATH=%PATH%;D:\dev\msys64\ucrt64\bin"

chcp 65001 >nul
cd /d "%~dp0"
set "PY="

where python >nul 2>&1 && set "PY=python"
if not defined PY (where py >nul 2>&1 && set "PY=py -3")
if not defined PY goto nopython

%PY% -c "import sys; raise SystemExit(0 if sys.version_info>=(3,9) else 1)" >nul 2>&1
if errorlevel 1 goto oldver

if "%~1"=="" (
    %PY% -m zwyy repl
    goto end
)

echo %~x1 | findstr /i "^\.zwyy$" >nul
if not errorlevel 1 (
    %PY% -m zwyy run %*
    goto end
)

%PY% -m zwyy %*
goto end

:nopython
echo.
echo  [!] Python 3.9+ not found.
echo      Install from https://www.python.org/downloads/
echo      Tick "Add python.exe to PATH" during setup, then double-click this file again.
echo      Opening README.md ...
echo.
start "" "README.md"
pause
goto end

:oldver
echo.
echo  [!] Python too old, 3.9 or newer required. Yours:
%PY% -V
echo      Install from https://www.python.org/downloads/
echo.
pause
goto end

:end
