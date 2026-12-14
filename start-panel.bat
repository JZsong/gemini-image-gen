@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Gemini 生图控制台
python panel.py %*
if errorlevel 1 (
  echo.
  echo [错误] 启动失败：请确认已安装 Python 3.8+ 并已加入 PATH：https://www.python.org/downloads/
  pause
)
