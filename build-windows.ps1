# Script tự động đóng gói XQ-Karaoke thành bộ cài đặt Windows (.exe)
# Chạy bằng PowerShell trên Windows 10/11 (đã cài Node.js 20+ và Python 3.11)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "=== 1. Chuẩn bị thư mục resources/bin (FFmpeg, yt-dlp, Rubber Band) ===" -ForegroundColor Cyan
$BinDir = Join-Path $Root "resources\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

# Tải yt-dlp.exe
if (!(Test-Path (Join-Path $BinDir "yt-dlp.exe"))) {
    Write-Host "Đang tải yt-dlp.exe..."
    Invoke-WebRequest -Uri "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" -OutFile (Join-Path $BinDir "yt-dlp.exe")
}

# Tải FFmpeg static Windows (Gyan.dev essentials)
if (!(Test-Path (Join-Path $BinDir "ffmpeg.exe"))) {
    Write-Host "Đang tải FFmpeg cho Windows..."
    $ffZip = Join-Path $env:TEMP "ffmpeg-release-essentials.zip"
    $ffExt = Join-Path $env:TEMP "ffmpeg-extract"
    Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ffZip
    if (Test-Path $ffExt) { Remove-Item -Recurse -Force $ffExt }
    Expand-Archive -Path $ffZip -DestinationPath $ffExt
    $ffBin = Get-ChildItem -Path $ffExt -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
    $fpBin = Get-ChildItem -Path $ffExt -Recurse -Filter "ffprobe.exe" | Select-Object -First 1
    Copy-Item $ffBin.FullName -Destination (Join-Path $BinDir "ffmpeg.exe")
    Copy-Item $fpBin.FullName -Destination (Join-Path $BinDir "ffprobe.exe")
}

# Tải Rubber Band CLI (hỗ trợ Key Shift ±6 bán cung)
if (!(Test-Path (Join-Path $BinDir "rubberband.exe"))) {
    Write-Host "Đang tải Rubber Band CLI cho Windows..."
    $rbZip = Join-Path $env:TEMP "rubberband-win64.zip"
    $rbExt = Join-Path $env:TEMP "rubberband-extract"
    Invoke-WebRequest -Uri "https://breakfastquay.com/files/releases/rubberband-4.0.0-gpl-executable-windows64.zip" -OutFile $rbZip
    if (Test-Path $rbExt) { Remove-Item -Recurse -Force $rbExt }
    Expand-Archive -Path $rbZip -DestinationPath $rbExt
    Get-ChildItem -Path $rbExt -Recurse -Include "*.exe","*.dll" | Copy-Item -Destination $BinDir
}

Write-Host "=== 2. Tạo môi trường ảo Python & Biên dịch Backend (PyInstaller) ===" -ForegroundColor Cyan
$VenvDir = Join-Path $Root "backend\.venv"
if (!(Test-Path $VenvDir)) {
    python -m venv $VenvDir
}
$Pip = Join-Path $VenvDir "Scripts\pip.exe"
$PyInstaller = Join-Path $VenvDir "Scripts\pyinstaller.exe"

& $Pip install --upgrade pip
# Mặc định cài PyTorch CPU gọn nhẹ để file setup.exe không vượt ngưỡng 2GB của NSIS
& $Pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
& $Pip install -r (Join-Path $Root "backend\requirements.txt")

Push-Location (Join-Path $Root "backend")
& $PyInstaller --noconfirm --distpath "..\resources" "xq-backend.spec"
Pop-Location

Write-Host "=== 3. Cài đặt gói Node.js & Đóng gói Electron thành XQ-Karaoke-Setup.exe ===" -ForegroundColor Cyan
npm install
npm --prefix frontend install
npm run dist:win

Write-Host "=== HOÀN TẤT! File cài đặt nằm tại thư mục release\ ===" -ForegroundColor Green
Get-ChildItem (Join-Path $Root "release") -Filter "*.exe"
