@echo off
title THE MACHINE - on yuz sunucusu
start "THE MACHINE sunucu" py -3 -m http.server 8777 --bind 127.0.0.1 --directory "%~dp0"
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8777/
