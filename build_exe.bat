@echo off
cd /d "%~dp0"
echo Memasang PyInstaller...
python -m pip install --upgrade pyinstaller
echo Membuat DeskFence.exe...
python -m PyInstaller --onefile --noconsole --name DeskFence deskfence.py
echo.
echo Selesai! File ada di folder dist\DeskFence.exe
pause
