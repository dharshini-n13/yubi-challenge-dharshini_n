@echo off
REM One command for native Windows (cmd / PowerShell):   run.bat
cd /d "%~dp0"
py -3 -m venv .venv || python -m venv .venv
.venv\Scripts\pip install -q -r requirements-dev.txt
set PYTHONPATH=src
.venv\Scripts\python -m bondengine demo %*
echo Open out\report.html in your browser.
