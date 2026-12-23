@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

set "CODE="
for %%P in (
    "%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd"
    "%ProgramFiles%\Microsoft VS Code\bin\code.cmd"
    "%ProgramFiles(x86)%\Microsoft VS Code\bin\code.cmd"
    "D:\dev\vscode\bin\code.cmd"
) do (
    if exist %%P if not defined CODE set "CODE=%%~P"
)

rem 找最新的 vsix 安装包
set "VSIX="
for /f "delims=" %%F in ('dir /b /o-d "%~dp0zwyy-*.vsix" 2^>nul') do (
    if not defined VSIX set "VSIX=%~dp0%%F"
)

if not defined VSIX (
    echo [错误] 编辑器目录里没有 zwyy-*.vsix
    echo        先运行：python 编辑器\打包插件.py
    pause
    exit /b 1
)

if not defined CODE (
    echo [错误] 没找到 VS Code 命令行 code.cmd
    echo        请手动执行：
    echo        code --install-extension "%VSIX%"
    pause
    exit /b 1
)

echo 使用：!CODE!
echo 安装：!VSIX!
"!CODE!" --install-extension "!VSIX!" --force

echo.
echo 装好后请「完全退出 VS Code」再打开：.zwyy 会着色，写错类型会出现红色波浪线。
pause
