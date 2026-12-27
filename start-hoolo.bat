@echo off
chcp 65001 >nul
title Hoolo
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_hoolo.ps1" %*
if errorlevel 1 pause
