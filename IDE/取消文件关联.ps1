# 撤销 .zwyy 的文件关联，恢复到 Windows 默认（双击会问你用什么打开）
$根 = "HKCU:\Software\Classes"
Remove-Item -Path "$根\.zwyy" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$根\幼雅程序" -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "✓ 已撤销 .zwyy 关联" -ForegroundColor Green
