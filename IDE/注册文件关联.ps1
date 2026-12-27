# 把 .zwyy 双击默认交给幼雅 IDE（只写 HKCU，不需要管理员，随时可撤）
# pythonw.exe 不用你配：包里有就用包里的，没有就从 PATH / py 启动器里自己找。
param([string]$解释器 = "")
$错误 = $false
try {
    $根 = "HKCU:\Software\Classes"
    $本目录 = Split-Path -Parent $MyInvocation.MyCommand.Path
    $工作树 = Split-Path -Parent $本目录
    $ide = Join-Path $本目录 "幼雅IDE.pyw"
    $ico = Join-Path $本目录 "幼雅.ico"
    if (-not (Test-Path $ide)) { throw "找不到 IDE：$ide" }

    $pyw = $null
    if ($解释器) {
        $带窗 = $解释器 -replace "python\.exe$", "pythonw.exe"
        if (Test-Path $带窗) { $pyw = $带窗 }
        elseif (Test-Path $解释器) { $pyw = $解释器 }
    }
    $候选 = @(
        (Join-Path $工作树 "python\pythonw.exe"),
        (Join-Path $本目录 "..\python\pythonw.exe")
    )
    foreach ($c in $候选) {
        if (Test-Path $c) { $pyw = (Resolve-Path $c).Path; break }
    }
    if (-not $pyw) {
        $w = Get-Command pythonw.exe -ErrorAction SilentlyContinue
        if ($w) { $pyw = $w.Source }
    }
    if (-not $pyw) {
        # 从 py 启动器问它在用哪个 Python，再把 python.exe 换成 pythonw.exe
        $py = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($py) {
            $真 = & $py.Source -3 -c "import sys; print(sys.executable)" 2>$null
            if ($真) {
                $带窗 = $真 -replace "python\.exe$", "pythonw.exe"
                if (Test-Path $带窗) { $pyw = $带窗 }
            }
        }
    }
    if (-not $pyw) {
        # 最后一条：当前这个 PowerShell 会话里跑 Python 的那个解释器
        $p = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($p) {
            $带窗 = $p.Source -replace "python\.exe$", "pythonw.exe"
            if (Test-Path $带窗) { $pyw = $带窗 }
        }
    }
    if (-not $pyw) {
        throw "找不到 pythonw.exe。先双击工作树里的 一键配置.bat 把 Python 装上，再回来跑这个脚本。"
    }
    # 这个解释器得真有 tkinter，否则双击 .zwyy 会开出一片空白
    $查 = $pyw -replace "pythonw\.exe$", "python.exe"
    if (Test-Path $查) {
        & $查 -c "import tkinter" 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw "找到的 Python 没装 tkinter（$查）。重装 Python 时勾上 tcl/tk and IDLE，或者双击 一键配置.bat 看它怎么说。"
        }
    }
    Write-Host "[信息] 用这个解释器：$pyw"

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
    Write-Host "[OK] .zwyy 已关联到幼雅 IDE（换机器 / 换 Python 后重跑这个脚本即可）" -ForegroundColor Green
} catch {
    $错误 = $true
    Write-Host "[失败] $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "       也可以直接双击工作树里的 一键配置.bat，它会顺手把这一步做掉。" -ForegroundColor Yellow
}
if ($错误) { exit 1 }
