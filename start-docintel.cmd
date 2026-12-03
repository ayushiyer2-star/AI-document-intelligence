@echo off
rem Double-click to start DocIntel: brings the DocIntel server (Claude gateway, in Docker) online and opens the app.
rem -ExecutionPolicy Bypass applies to this one script only; no system setting is changed.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-docintel.ps1" %*
if errorlevel 1 pause
