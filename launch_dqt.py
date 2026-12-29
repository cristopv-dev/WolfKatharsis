"""Single-console launcher for WolfKatharsis (FastAPI + React).

Starts uvicorn and opens the default browser only after /api/health responds OK.
"""

from __future__ import annotations

import os
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

import sys

if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    DATA_HOME = Path.home() / ".wolfkatharsis"
    DATA_HOME.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DQT_DATA_DIR", str(DATA_HOME / "data"))
    os.environ.setdefault("DQT_REPORTS_DIR", str(DATA_HOME / "reports"))
else:
    PROJECT_ROOT = Path(__file__).resolve().parent
FRONTEND_ENTRY = PROJECT_ROOT / "frontend" / "dist" / "index.html"
HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"
HEALTH_URL = f"{URL}/api/health"


def _wait_and_open_browser(timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=1.0) as resp:
                if resp.status == 200:
                    print(f"Servidor listo. Abriendo {URL} ...")
                    webbrowser.open(URL)
                    return
        except Exception:
            time.sleep(0.25)
    print(f"No se pudo verificar el servidor en {timeout_s:.0f}s. Abre manualmente: {URL}")


def _is_already_running() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    os.chdir(PROJECT_ROOT)
    if not FRONTEND_ENTRY.is_file():
        raise SystemExit(
            "[WolfKatharsis] No se encontro frontend\\dist\\index.html. "
            "Ejecuta Iniciar_WolfKatharsis.bat para preparar la aplicacion."
        )
    if _is_already_running():
        print(f"WolfKatharsis ya está en ejecución en {URL}.")
        print("Cierra la otra ventana de consola si deseas iniciarlo de nuevo.")
        return
    print("Iniciando WolfKatharsis...")
    print("Esperando a que el servidor esté listo antes de abrir el navegador...")
    threading.Thread(target=_wait_and_open_browser, daemon=True).start()
    uvicorn.run("api_server:app", host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
