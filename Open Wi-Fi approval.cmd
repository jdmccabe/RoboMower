@echo off
echo This opens Windows approval for the temporary mower Wi-Fi test rule.
echo It does not connect to the mower or install firmware.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0firmware-research\request_wifi_approval.ps1"
echo.
pause
