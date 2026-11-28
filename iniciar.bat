@echo off
cd /d "%~dp0"
start "" http://localhost:8323
.venv\Scripts\python -m base --lan %*
pause
