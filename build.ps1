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
# Some Python distributions load an additional public certificate policy file
# from ssl.py's directory. Preserve it when freezing that interpreter.
$sslPolicy = & $python -c "import ssl; from pathlib import Path; print(Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
$sslDataArgs = @()
# Stamp release/source identity into the executable, including manual builds.
& $python -c "from pathlib import Path; import os,subprocess,re; p=Path('app/build_info.py'); s=p.read_text('utf-8'); revision=os.environ.get('GITHUB_SHA',''); tag=os.environ.get('GITHUB_REF_NAME',''); revision=revision or (subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True).stdout.strip() if Path('.git').exists() else ''); s=re.sub(r'SOURCE_REVISION = .*', 'SOURCE_REVISION = '+repr(revision),s) if revision else s; s=re.sub(r'VERSION = .*','VERSION = '+repr(tag.removeprefix('v')),s) if re.fullmatch(r'v?\d+\.\d+\.\d+',tag) else s; p.write_text(s,'utf-8')"
if ($LASTEXITCODE -ne 0) { throw 'Build identity failed.' }
if (Test-Path -LiteralPath $sslPolicy) {
    $sslDataArgs = @('--add-data', "$sslPolicy;.")
}
& $python -m PyInstaller --noconfirm --clean --windowed --onedir --name '浮光歌词' --icon 'assets\app.ico' `
    --collect-all winrt --collect-all comtypes --collect-all pycaw --collect-all opencc --collect-all pywinauto `
    --add-data 'build\font-assets;assets\fonts' `
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtPdf --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick @sslDataArgs run.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
Copy-Item -LiteralPath '使用说明.md' -Destination 'dist\浮光歌词\使用说明.md' -Force
Copy-Item -LiteralPath 'LICENSE' -Destination 'dist\浮光歌词\LICENSE.txt' -Force
Copy-Item -LiteralPath 'THIRD_PARTY.md' -Destination 'dist\浮光歌词\THIRD_PARTY.md' -Force
Copy-Item -LiteralPath '测试记录.md' -Destination 'dist\浮光歌词\测试记录.md' -Force
Copy-Item -LiteralPath 'docs' -Destination 'dist\浮光歌词' -Recurse -Force
Copy-Item -LiteralPath 'README.md' -Destination 'dist\浮光歌词\README.md' -Force
Copy-Item -LiteralPath 'CHANGELOG.md' -Destination 'dist\浮光歌词\CHANGELOG.md' -Force
Copy-Item -LiteralPath 'auto_connect.py' -Destination 'dist\浮光歌词\auto_connect.py' -Force
Copy-Item -LiteralPath '自动连接与诊断.ps1' -Destination 'dist\浮光歌词\自动连接与诊断.ps1' -Force
Copy-Item -LiteralPath '自动连接与诊断.cmd' -Destination 'dist\浮光歌词\自动连接与诊断.cmd' -Force
Copy-Item -LiteralPath 'templates' -Destination 'dist\浮光歌词' -Recurse -Force
New-Item -ItemType Directory -Force -Path 'dist\浮光歌词\预览' | Out-Null
foreach ($previewName in @('01-仅显示歌词.png','02-悬停控制栏.png','03-外观与快捷键.png','08-音量调节.png')) {
    Copy-Item -LiteralPath (Join-Path '预览' $previewName) -Destination 'dist\浮光歌词\预览' -Force
}
New-Item -ItemType File -Force -Path 'dist\浮光歌词\portable.flag' | Out-Null
Write-Host 'Build complete: dist\浮光歌词\浮光歌词.exe'
