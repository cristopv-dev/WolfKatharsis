@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto setup_failed

if not exist ".venv\Scripts\python.exe" (
    echo [WolfKatharsis] Configurando entorno por primera vez...
    where uv >nul 2>&1
    if not errorlevel 1 (
        uv sync --extra web
        if errorlevel 1 goto setup_failed
    ) else (
        where python >nul 2>&1
        if errorlevel 1 goto python_missing
        python -m venv .venv
        if errorlevel 1 goto setup_failed
        ".venv\Scripts\python.exe" -m pip install -e ".[web]"
        if errorlevel 1 goto setup_failed
    )
)

if not exist ".venv\Scripts\python.exe" goto setup_failed

if not exist "frontend\dist\index.html" (
    echo [WolfKatharsis] Preparando la interfaz web...
    where npm >nul 2>&1
    if errorlevel 1 goto npm_missing
    call npm --prefix frontend ci
    if errorlevel 1 (
        echo [WolfKatharsis] npm ci fallo; intentando npm install...
        call npm --prefix frontend install
        if errorlevel 1 goto setup_failed
    )
    call npm --prefix frontend run build
    if errorlevel 1 goto setup_failed
)

if not exist "frontend\dist\index.html" goto setup_failed

echo [WolfKatharsis] Iniciando la aplicacion...
".venv\Scripts\python.exe" launch_dqt.py
if errorlevel 1 (
    echo [WolfKatharsis] La aplicacion termino con un error.
    pause
    exit /b 1
)
exit /b 0

:python_missing
echo [WolfKatharsis] No se encontro Python. Instala Python 3.11 o superior y vuelve a intentarlo.
pause
exit /b 1

:npm_missing
echo [WolfKatharsis] No se encontro npm. Instala Node.js y vuelve a intentarlo.
pause
exit /b 1

:setup_failed
echo [WolfKatharsis] No se pudo preparar o iniciar la aplicacion. Revisa los mensajes anteriores.
pause
exit /b 1
