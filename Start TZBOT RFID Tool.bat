@echo off
rem Runs the tool from source with Python (use this if you prefer it to the .exe)
cd /d "%~dp0"
where py >nul 2>nul && (py -3 run.py %* & goto :eof)
where python >nul 2>nul && (python run.py %* & goto :eof)
echo Python 3.8 or newer is not installed. Use "TZBOT RFID Tool.exe" instead, or install Python from python.org.
pause
