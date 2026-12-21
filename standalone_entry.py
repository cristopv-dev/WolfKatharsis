"""Frozen entry point for the portable Data Quality Toolkit executable.

PyInstaller bundles this file, Streamlit, the engine and ``app.py``. At runtime
the script starts Streamlit on a free localhost port and opens the browser.
"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    parser = argparse.ArgumentParser(description="Data Quality Toolkit portable")
    parser.add_argument("--port", type=int, default=0, help="Puerto fijo (0 = automatico).")
    parser.add_argument("--no-browser", action="store_true", help="No abre el navegador.")
    parser.add_argument("--check", action="store_true", help="Verifica rutas y sal.")
    args = parser.parse_args()

    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent

    if args.check:
        from dqt.config import DATA_DIR, PROJECT_ROOT, REPORTS_DIR

        print(f"frozen: {getattr(sys, 'frozen', False)}")
        print(f"base: {base}")
        print(f"project_root: {PROJECT_ROOT}")
        print(f"data_dir: {DATA_DIR}")
        print(f"reports_dir: {REPORTS_DIR}")
        print(f"app.py: {'OK' if (base / 'app.py').is_file() else 'FALTA'}")
        return 0

    app = base / "app.py"
    if not app.is_file():
        print(f"Error: no se encontro {app}.")
        return 2

    port = args.port or _free_port()
    if port < 1 or port > 65535:
        print("Error: puerto invalido.")
        return 2

    from streamlit.web import cli as stcli

    sys.argv = [
        "streamlit",
        "run",
        str(app),
        "--server.address",
        "127.0.0.1",
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--global.developmentMode",
        "false",
        "--browser.gatherUsageStats",
        "false",
    ]

    url = f"http://127.0.0.1:{port}/"
    if not args.no_browser:
        def _open_browser() -> None:
            time.sleep(5)
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Thread(target=_open_browser, daemon=True).start()

    print(f"Data Quality Toolkit en {url}", flush=True)
    return int(stcli.main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())