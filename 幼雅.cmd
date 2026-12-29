@echo off
rem youya / zwyy launcher  (pure ASCII on purpose)
setlocal EnableDelayedExpansion
set "YA_ROOT=%~dp0"
if "%YA_ROOT:~-1%"=="\" set "YA_ROOT=%YA_ROOT:~0,-1%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%YA_ROOT%"

set "PY="
if exist "%YA_ROOT%\runtime\python.exe" set "PY=%YA_ROOT%\runtime\python.exe"
if not defined PY if exist "%YA_ROOT%\.venv\Scripts\python.exe" set "PY=%YA_ROOT%\.venv\Scripts\python.exe"
if not defined PY if exist "%YA_ROOT%\.venv313\Scripts\python.exe" set "PY=%YA_ROOT%\.venv313\Scripts\python.exe"
if not defined PY for /f "delims=" %%p in ('where python 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY for /f "delims=" %%p in ('where py 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY (
  echo [youya] Python 3.9+ not found. Install it, or drop a portable python into runtime\python.exe
  exit /b 1
)

set "OLDCP="
for /f "tokens=2 delims=:" %%c in ('chcp') do set "OLDCP=%%c"
chcp 65001 >nul 2>nul

if "%~1"=="" (
  "%PY%" -X utf8 -m zwyy repl
) else (
  "%PY%" -X utf8 -m zwyy %*
)
set "RC=%ERRORLEVEL%"

if defined OLDCP chcp %OLDCP% >nul 2>nul
exit /b %RC%
