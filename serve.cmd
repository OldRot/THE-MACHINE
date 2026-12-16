@echo off
title MACHINE NODE API
py -3 "%~dp0machine_node.py" serve --port 8798 --interval 4
pause
