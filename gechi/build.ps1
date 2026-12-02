param([switch]$RefreshFonts)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $python)) {
    py -3.12 -m venv .venv
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
}
if ($RefreshFonts -or -not (Test-Path -LiteralPath 'assets\fonts\字体来源.json')) {
    & $python download_fonts.py
    if ($LASTEXITCODE -ne 0) { throw 'Font download failed.' }
}
$fontStage = Join-Path $PSScriptRoot 'build\font-assets'
New-Item -ItemType Directory -Force -Path $fontStage | Out-Null
foreach ($fontName in @('NotoSansSC','NotoSerifSC','LXGWWenKai','ZCOOLKuaiLe')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "assets\fonts\$fontName") -Destination $fontStage -Recurse -Force
}
& $python -m PyInstaller --noconfirm --clean --windowed --onedir --name '浮光歌词' --icon 'assets\app.ico' `
    --collect-all winrt --collect-all comtypes --collect-all pycaw --collect-all opencc --collect-all pywinauto `
    --add-data 'build\font-assets;assets\fonts' `
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick run.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
Copy-Item -LiteralPath '使用说明.md' -Destination 'dist\浮光歌词\使用说明.md' -Force
Copy-Item -LiteralPath 'LICENSE' -Destination 'dist\浮光歌词\LICENSE.txt' -Force
New-Item -ItemType File -Force -Path 'dist\浮光歌词\portable.flag' | Out-Null
Write-Host 'Build complete: dist\浮光歌词\浮光歌词.exe'
