param([string]$Source = '')
$ErrorActionPreference = 'Stop'
$executable = Join-Path $PSScriptRoot '浮光歌词.exe'
if (-not (Test-Path -LiteralPath $executable)) { throw '请把此脚本放在完整便携包的 浮光歌词.exe 旁边。' }
$report = Join-Path $PSScriptRoot '用户配置\连接诊断.json'
$arguments = @('--connection-report', $report)
if ($Source) { $arguments += @('--source', $Source) }
& $executable @arguments | Out-Null
if (Test-Path -LiteralPath $report) {
    Get-Content -LiteralPath $report -Raw -Encoding UTF8
    Write-Host "诊断结果已保存：$report"
} else { throw '尚未生成诊断报告，请检查 用户配置\app.log。' }
