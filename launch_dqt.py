"""Single-console launcher for Data Quality Toolkit (FastAPI + React).

Starts uvicorn and opens the default browser only after /api/health responds OK.
"""

from __future__ import annotations

import threading
import time
import urllib.request
import webbrowser

import uvicorn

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
    if _is_already_running():
        print(f"Data Quality Toolkit ya está en ejecución en {URL}.")
        print("Cierra la otra ventana de consola si deseas iniciarlo de nuevo.")
        return
    print("Iniciando Data Quality Toolkit (Terracotta Lab)...")
    print("Esperando a que el servidor esté listo antes de abrir el navegador...")
    threading.Thread(target=_wait_and_open_browser, daemon=True).start()
    uvicorn.run("api_server:app", host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
