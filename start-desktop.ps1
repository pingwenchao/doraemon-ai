$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DesktopDir = Join-Path $ProjectDir "desktop"

if (-not (Test-Path (Join-Path $DesktopDir "node_modules"))) {
    Write-Host "[提示] 首次使用桌面悬浮窗，请先安装 Electron 依赖：" -ForegroundColor Yellow
    Write-Host "  cd desktop; npm install" -ForegroundColor Cyan
    exit 1
}

Set-Location $DesktopDir
npm start
