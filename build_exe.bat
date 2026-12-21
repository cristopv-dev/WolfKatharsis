@echo off
setlocal
cd /d "%~dp0"

.venv\Scripts\python -m PyInstaller --onefile --console --name IniciarDQT --clean --noconfirm IniciarDQT.py
if errorlevel 1 exit /b 1

copy /Y dist\IniciarDQT.exe IniciarDQT.exe >nul
if errorlevel 1 exit /b 1

rmdir /s /q build
rmdir /s /q dist
echo Listo: IniciarDQT.exe
pause