@echo off
chcp 65001 >nul
if not exist "%~dp0浮光歌词.exe" (
    echo 请把此脚本放在完整便携包的浮光歌词.exe旁边。
    exit /b 1
)
start "" /wait "%~dp0浮光歌词.exe" --connection-report "%~dp0用户配置\连接诊断.json"
if not exist "%~dp0用户配置\连接诊断.json" exit /b 1
echo 诊断完成：%~dp0用户配置\连接诊断.json
