# =============================================================================
# 哆啦A梦 AI 伴侣 - RTX 4060 (8GB) 本地语音增强依赖一键安装脚本 (可选)
# 注意：将下载 PyTorch CUDA、FunASR (SenseVoice) 与 openWakeWord，体积约 3~5 GB
# =============================================================================
$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$PipExe = Join-Path $ProjectDir ".venv\Scripts\pip.exe"

if (-not (Test-Path $PipExe)) {
    Write-Host "[错误] 未找到 .venv\Scripts\pip.exe，请先初始化 Python 3.12 虚拟环境。" -ForegroundColor Red
    exit 1
}

Write-Host ">>> 步骤 1/3: 安装 PyTorch + torchaudio (CUDA 12.1)..." -ForegroundColor Cyan
& $PipExe install torch torchaudio --index-url https://download.pytorch.org/whl/cu121

Write-Host ">>> 步骤 2/3: 安装 FunASR & ModelScope (SenseVoiceSmall，约 1GB 显存)..." -ForegroundColor Cyan
& $PipExe install funasr modelscope

Write-Host ">>> 步骤 3/3: 安装 openWakeWord & onnxruntime-gpu (离线唤醒词)..." -ForegroundColor Cyan
& $PipExe install openwakeword onnxruntime-gpu

Write-Host ""
Write-Host "[完成] RTX 4060 本地语音增强依赖安装完毕！" -ForegroundColor Green
Write-Host "下一步：" -ForegroundColor Yellow
Write-Host "  1. 在网页右侧「大脑与声音」设置中将 ASR 切换为「本地 SenseVoice」。"
Write-Host "  2. 若要使用 CosyVoice / GPT-SoVITS，请独立启动对应本地 HTTP 服务 (默认端口 9880)。"
Write-Host "  3. 提醒：角色音色微调样本仅限个人私下娱乐学习使用，勿公开传播或商用。"
