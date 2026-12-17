@echo off
REM Hands executor: UIA kod yolu icin YUKSELTILMIS terminal gerekir (UIPI).
REM Bu script kendini yonetici olarak yeniden baslatir; backend su an dry-run
REM oldugu icin gercek tiklama yapmaz, sadece intent'leri loglar.
cd /d "%~dp0"
powershell -NoProfile -Command "if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Start-Process python -Verb RunAs -ArgumentList 'machine_hands.py' -WorkingDirectory '%cd%' ; exit }"
python machine_hands.py
pause
