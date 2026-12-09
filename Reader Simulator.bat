@echo off
rem Fake reader for trying the tool without hardware: connect to  socket://127.0.0.1:7777
cd /d "%~dp0"
where py >nul 2>nul && (py -3 tools\sim_reader.py --tcp 7777 & goto :eof)
where python >nul 2>nul && (python tools\sim_reader.py --tcp 7777 & goto :eof)
echo The simulator needs Python 3.8 or newer (python.org). The tool itself does not.
pause
