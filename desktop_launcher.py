import multiprocessing
import os
import socket
import sys
import threading
import time
import webbrowser


def get_base_dir() -> str:
    """Return runtime base directory (PyInstaller _MEIPASS or repo root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def find_free_port(preferred: int = 8501) -> int:
    """Return preferred port if free, otherwise an OS-assigned free port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_server(host: str, port: int, timeout: float = 20.0) -> bool:
    """Poll TCP port until Streamlit is accepting connections."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.25)
    return False


def launch_ui_controller(url: str, port: int) -> None:
    """Wait for server, open browser, and display a clean desktop control dialog."""
    wait_for_server("127.0.0.1", port)
    webbrowser.open(url)

    try:
        import tkinter as tk
        from tkinter import ttk

        root = tk.Tk()
        root.title("Ford AI Tuning Suite")
        root.geometry("380x165")
        root.resizable(False, False)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="Ford AI Tuning Suite está en ejecución",
            font=("Segoe UI", 11, "bold"),
        ).pack(pady=(0, 6))

        ttk.Label(
            frame,
            text=f"Interfaz local: {url}",
            font=("Segoe UI", 9),
        ).pack(pady=(0, 14))

        btn_row = ttk.Frame(frame)
        btn_row.pack()

        ttk.Button(
            btn_row,
            text="Abrir en navegador",
            command=lambda: webbrowser.open(url),
        ).pack(side="left", padx=6)

        def on_close() -> None:
            try:
                root.destroy()
            finally:
                os._exit(0)

        ttk.Button(
            btn_row,
            text="Cerrar aplicación",
            command=on_close,
        ).pack(side="left", padx=6)

        root.protocol("WM_DELETE_WINDOW", on_close)
        root.mainloop()
    except Exception:
        # Fallback if tkinter is unavailable
        print(f"Ford AI Tuning Suite running at {url}")


def main() -> None:
    base_dir = get_base_dir()
    os.chdir(base_dir)
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)

    app_path = os.path.join(base_dir, "app.py")
    if not os.path.isfile(app_path):
        raise FileNotFoundError(f"No se encontró app.py en {base_dir}")

    port = find_free_port(8501)
    url = f"http://127.0.0.1:{port}"

    ui_thread = threading.Thread(
        target=launch_ui_controller,
        args=(url, port),
        daemon=True,
    )
    ui_thread.start()

    from streamlit.web import cli as stcli

    sys.argv = [
        "streamlit",
        "run",
        app_path,
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
        "--global.developmentMode=false",
    ]
    sys.exit(stcli.main())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
