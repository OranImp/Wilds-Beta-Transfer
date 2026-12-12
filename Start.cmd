@echo off
chcp 65001 >nul
cd /d "%~dp0"
".\runtime\python.exe" -B -X utf8 ".\transfer.py"
pause
