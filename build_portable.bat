@echo off
setlocal
cd /d "%~dp0"

.venv\Scripts\python -m PyInstaller --onefile --console --name DQT_Portable --clean --noconfirm --add-data "app.py;." --collect-all dqt --collect-all pandas --collect-all openpyxl --collect-all streamlit --collect-all altair standalone_entry.py
if errorlevel 1 exit /b 1

copy /Y dist\DQT_Portable.exe DQT_Portable.exe >nul
if errorlevel 1 exit /b 1

rmdir /s /q build
rmdir /s /q dist
del /q DQT_Portable.spec 2>nul
echo Listo: DQT_Portable.exe
pause