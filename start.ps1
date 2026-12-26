$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[提示] 已自动从 .env.example 生成 .env 配置文件，你也可以在网页右侧「设置」面板中填写 API Key。" -ForegroundColor Cyan
}

$VenvPython = Join-Path $ProjectDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[错误] 未找到虚拟环境 .venv，请先使用 Python 3.12 创建虚拟环境并安装 requirements.txt。" -ForegroundColor Red
    exit 1
}

$HostAddr = "127.0.0.1"
$Port = "8765"

if (Test-Path ".env") {
    Get-Content ".env" | ForEach-Object {
        if ($_ -match "^HOST=(.+)$") { $HostAddr = $Matches[1].Trim() }
        if ($_ -match "^PORT=(.+)$") { $Port = $Matches[1].Trim() }
    }
}

Write-Host "========================================" -ForegroundColor Blue
Write-Host "  哆啦A梦 AI 伴侣 v0.1 正在启动..." -ForegroundColor Cyan
Write-Host "  浏览器访问地址: http://$HostAddr`:$Port" -ForegroundColor Yellow
Write-Host "========================================" -ForegroundColor Blue

& $VenvPython -m uvicorn backend.main:app --host $HostAddr --port $Port
