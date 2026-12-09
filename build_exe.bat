@echo off
rem Optional: build one "LR-1008 Configurator.exe" that runs on PCs without Python.
rem Needs Python on THIS PC once. The .exe appears in the "dist" folder.
cd /d "%~dp0"
py -3 -m pip install --upgrade pyinstaller pyserial || goto :err
py -3 -m PyInstaller --noconfirm --onefile --name "LR-1008 Configurator" --add-data "web;web" --paths vendor run.py || goto :err
echo.
echo Done: dist\LR-1008 Configurator.exe
pause
exit /b 0
:err
echo Build failed.
pause
exit /b 1
