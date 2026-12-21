"""Starter executable for the Data Quality Toolkit.

The launcher is intentionally small: it runs the project's virtual environment
and Streamlit, waits for the local server, and opens the default browser. Keep
the .exe in the project root next to ``app.py`` and ``.venv``.
"""

from __future__ import annotations

import argparse
import http.client
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

APP_NAME = "Data Quality Toolkit"
STARTUP_TIMEOUT_SECONDS = 45.0


def _base_dir() -> Path:
    """Return the project root for a frozen exe or a source run."""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _free_port() -> int:
    """Ask the OS for an unused localhost port."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _server_ready(
    port: int,
    process: subprocess.Popen,
    timeout: float = STARTUP_TIMEOUT_SECONDS,
) -> bool:
    """Poll the local Streamlit health endpoint until it responds."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1.0)
            connection.request("GET", "/_stcore/health")
            response = connection.getresponse()
            response.read()
            connection.close()
            if response.status == 200:
                return True
        except OSError:
            pass
        time.sleep(0.25)
    return False


def _check_environment(base: Path) -> int:
    """Verify the app and virtualenv without starting the server."""

    app = base / "app.py"
    python = base / ".venv" / "Scripts" / "python.exe"

    print(f"Proyecto: {base}")
    print(f"app.py: {'OK' if app.is_file() else 'FALTA'}")
    print(f"Entorno virtual: {'OK' if python.is_file() else 'FALTA'}")

    if not app.is_file() or not python.is_file():
        return 2

    check = subprocess.run(
        [str(python), "-c", "import streamlit, dqt"],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        print("Dependencias: FALTAN")
        print('Instala con: uv pip install -e ".[dev]"')
        return 3

    print("Dependencias: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inicia Data Quality Toolkit en un servidor local."
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Puerto fijo (0 = automatico).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="No abre el navegador por defecto.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verifica el entorno y sale sin iniciar la plataforma.",
    )
    args = parser.parse_args(argv)

    base = _base_dir()
    if args.check:
        return _check_environment(base)

    app = base / "app.py"
    python = base / ".venv" / "Scripts" / "python.exe"

    if not app.is_file():
        print(f"Error: no se encontro {app}.")
        print("Coloca el iniciador en la raiz del proyecto, junto a app.py y .venv.")
        return 2
    if not python.is_file():
        print(f"Error: no se encontro el entorno virtual: {python}")
        print('Crea e instala el entorno con: uv venv && uv pip install -e ".[dev]"')
        return 2

    check = subprocess.run(
        [str(python), "-c", "import streamlit, dqt"],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        print("Error: faltan dependencias en el entorno virtual.")
        print('Instalalas con: uv pip install -e ".[dev]"')
        return 3

    port = args.port or _free_port()
    if port < 1 or port > 65535:
        print("Error: puerto invalido.")
        return 2

    command = [
        str(python),
        "-m",
        "streamlit",
        "run",
        str(app),
        "--server.address",
        "127.0.0.1",
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
    ]

    print(f"=== {APP_NAME} ===")
    print(f"Proyecto: {base}")
    print(f"Puerto:   {port}")
    print("Iniciando servidor local...", flush=True)

    process = subprocess.Popen(command, cwd=str(base))
    exit_code = 1

    try:
        if not _server_ready(port, process):
            if process.poll() is None:
                print("Error: el servidor no respondio a la espera.")
            else:
                exit_code = int(process.returncode or 1)
                print(f"Error: el servidor detuvo con codigo {exit_code}.")
            return exit_code

        url = f"http://127.0.0.1:{port}/"
        print(f"Servidor listo: {url}", flush=True)

        if not args.no_browser:
            try:
                webbrowser.open(url)
                print("Abriendo el navegador por defecto...", flush=True)
            except Exception:
                print("No se pudo abrir el navegador; abre la URL manualmente.")

        print("La plataforma esta en ejecucion. Cierra esta ventana para detenerla.")
        exit_code = int(process.wait())
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\nPresiona Enter para cerrar...")
        except EOFError:
            pass

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())