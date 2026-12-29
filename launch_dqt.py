"""Single-entry launcher for WolfKatharsis (FastAPI + React).

Features:
- Persistent logging in %LOCALAPPDATA%/WolfKatharsis/logs (or ~/.wolfkatharsis/logs).
- Lightweight native splash window (tkinter) shown immediately on launch.
- Detects an already-running healthy WolfKatharsis instance and reuses it.
- Falls back to a free local port if port 8000 is occupied by another program.
- Opens the default browser only after GET /api/health returns 200 OK.
- Generates WOLFKATHARSIS_SHUTDOWN_TOKEN for protected POST /api/shutdown.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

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
DEFAULT_PORT = 8000


def _log_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / "WolfKatharsis" / "logs"
    else:
        path = Path.home() / ".wolfkatharsis" / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _setup_logging() -> Path:
    log_path = _log_dir() / "wolfkatharsis.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8")],
    )
    return log_path


def _show_error_dialog(message: str) -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message, "WolfKatharsis — Error", 0x10)
            return
        except Exception:
            pass
    print(message, file=sys.stderr)


def _is_wolfkatharsis_running(port: int) -> bool:
    url = f"http://{HOST}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.8) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("app") == "WolfKatharsis" and data.get("status") == "ok"
    except Exception:
        return False


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((HOST, port)) == 0


def _find_free_port(preferred: int = DEFAULT_PORT) -> int:
    if not _port_in_use(preferred):
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return int(s.getsockname()[1])


def _state_file() -> Path:
    return _log_dir().parent / "active_instance.json"


def _read_active_instance() -> tuple[int, str] | None:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        port = int(data["port"])
        token = str(data.get("token") or "")
        if _is_wolfkatharsis_running(port):
            return port, token
    except Exception:
        pass
    return None


def _write_active_instance(port: int, token: str) -> None:
    try:
        _state_file().write_text(
            json.dumps({"port": port, "pid": os.getpid(), "token": token}),
            encoding="utf-8",
        )
    except Exception:
        pass


def _start_splash(stop_event: threading.Event) -> None:
    if sys.platform != "win32" or os.environ.get("WOLFKATHARSIS_NO_SPLASH") == "1":
        return
    try:
        import tkinter as tk

        root = tk.Tk()
        root.title("WolfKatharsis")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        width, height = 340, 120
        sx = (root.winfo_screenwidth() - width) // 2
        sy = (root.winfo_screenheight() - height) // 2
        root.geometry(f"{width}x{height}+{sx}+{sy}")
        root.configure(bg="#FAF6F0")
        frame = tk.Frame(root, bg="#FAF6F0", highlightbackground="#D8CFC4", highlightthickness=1)
        frame.pack(fill="both", expand=True)
        tk.Label(
            frame,
            text="WolfKatharsis",
            font=("Segoe UI", 16, "bold"),
            fg="#2D2620",
            bg="#FAF6F0",
        ).pack(pady=(24, 4))
        tk.Label(
            frame,
            text="Iniciando WolfKatharsis v2.0.0...",
            font=("Segoe UI", 10),
            fg="#6B6056",
            bg="#FAF6F0",
        ).pack()

        def _poll() -> None:
            if stop_event.is_set():
                root.destroy()
            else:
                root.after(150, _poll)

        root.after(150, _poll)
        root.mainloop()
    except Exception:
        # Headless or tkinter unavailable; continue silently.
        pass


def _wait_and_open_browser(url: str, open_url: str, splash_stop: threading.Event, timeout_s: float = 45.0) -> None:
    health_url = f"{url}/api/health"
    no_browser = os.environ.get("WOLFKATHARSIS_NO_BROWSER") == "1"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                if resp.status == 200:
                    logging.info("Server ready at %s", url)
                    splash_stop.set()
                    if not no_browser:
                        webbrowser.open(open_url)
                    return
        except Exception:
            time.sleep(0.2)
    splash_stop.set()
    logging.warning("Timed out waiting for server at %s after %.0fs", url, timeout_s)


def main() -> None:
    log_path = _setup_logging()
    logging.info("Starting WolfKatharsis launcher (frozen=%s)", getattr(sys, "frozen", False))
    try:
        os.chdir(PROJECT_ROOT)
        if not FRONTEND_ENTRY.is_file():
            raise FileNotFoundError(
                f"No se encontró frontend\\dist\\index.html en {FRONTEND_ENTRY}."
            )

        existing = _read_active_instance()
        if existing is None and _is_wolfkatharsis_running(DEFAULT_PORT):
            existing = (DEFAULT_PORT, "")
        if existing is not None:
            existing_port, existing_token = existing
            existing_url = f"http://{HOST}:{existing_port}"
            open_url = f"{existing_url}/#token={existing_token}" if existing_token else existing_url
            logging.info("Existing WolfKatharsis instance detected at %s", existing_url)
            if os.environ.get("WOLFKATHARSIS_NO_BROWSER") != "1":
                webbrowser.open(open_url)
            return

        port = _find_free_port(DEFAULT_PORT)
        url = f"http://{HOST}:{port}"
        token = os.environ.setdefault("WOLFKATHARSIS_SHUTDOWN_TOKEN", secrets.token_urlsafe(32))
        open_url = f"{url}/#token={token}"
        _write_active_instance(port, token)
        logging.info("Binding WolfKatharsis server to %s", url)

        splash_stop = threading.Event()
        threading.Thread(target=_start_splash, args=(splash_stop,), daemon=True).start()
        threading.Thread(target=_wait_and_open_browser, args=(url, open_url, splash_stop), daemon=True).start()

        uvicorn.run("api_server:app", host=HOST, port=port, log_config=None)
    except Exception:
        tb = traceback.format_exc()
        logging.error("Fatal error during startup:\n%s", tb)
        _show_error_dialog(
            f"No se pudo iniciar WolfKatharsis.\n\nRevisa el log en:\n{log_path}"
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
