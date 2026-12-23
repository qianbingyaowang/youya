# 把 .zwyy 双击默认交给幼雅 IDE（只写 HKCU，不需要管理员，随时可撤）
$错误 = $false
try {
    $根 = "HKCU:\Software\Classes"
    $本目录 = Split-Path -Parent $MyInvocation.MyCommand.Path
    $pyw = "D:\dev\python311\pythonw.exe"
    $ide = Join-Path $本目录 "幼雅IDE.pyw"
    $ico = Join-Path $本目录 "幼雅.ico"
    if (-not (Test-Path $pyw)) { throw "找不到 pythonw.exe：$pyw" }
    if (-not (Test-Path $ide)) { throw "找不到 IDE：$ide" }

    New-Item -Path "$根\.zwyy" -Force | Out-Null
    Set-ItemProperty -Path "$根\.zwyy" -Name "(default)" -Value "幼雅程序"
    New-ItemProperty -Path "$根\.zwyy" -Name "Content Type" -Value "text/plain" -PropertyType String -Force | Out-Null

    New-Item -Path "$根\幼雅程序" -Force | Out-Null
    Set-ItemProperty -Path "$根\幼雅程序" -Name "(default)" -Value "幼雅 源文件"
    New-Item -Path "$根\幼雅程序\DefaultIcon" -Force | Out-Null
    Set-ItemProperty -Path "$根\幼雅程序\DefaultIcon" -Name "(default)" -Value "$ico,0"
    New-Item -Path "$根\幼雅程序\shell\open\command" -Force | Out-Null
    Set-ItemProperty -Path "$根\幼雅程序\shell\open\command" -Name "(default)" -Value "`"$pyw`" `"$ide`" `"%1`""

    # 旧的「选取应用」记录会盖住新关联，清掉
    Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.zwyy" -Recurse -Force -ErrorAction SilentlyContinue

    Add-Type -Namespace Win32 -Name Shell -MemberDefinition @"
[DllImport("shell32.dll")] public static extern void SHChangeNotify(int eventId, int flags, IntPtr item1, IntPtr item2);
"@ -ErrorAction SilentlyContinue
    [Win32.Shell]::SHChangeNotify(0x08000000, 0x0000, [IntPtr]::Zero, [IntPtr]::Zero)
    Write-Host "[OK] .zwyy 已关联到幼雅 IDE" -ForegroundColor Green
} catch {
    $错误 = $true
    Write-Host "[失败] $($_.Exception.Message)" -ForegroundColor Red
}
if ($错误) { exit 1 }
