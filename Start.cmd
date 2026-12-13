@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".\runtime\python.exe" (
    echo 找不到内置运行环境 .\runtime\python.exe 。
    echo 请勿在压缩包内直接双击运行，请先将整个压缩包完整解压到普通文件夹后再运行 Start.cmd。
    echo 也请勿下载 GitHub 的 Source code 源码包，请下载 Release 页面的 Win64 便携版压缩包（Wilds-Beta-Transfer-*-Win64.zip）。
    pause
    exit /b 1
)
".\runtime\python.exe" -B -X utf8 ".\transfer.py"
pause
