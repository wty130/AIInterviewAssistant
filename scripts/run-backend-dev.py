"""Run the backend with auto-reload, used by scripts/start-dev.cjs.

uvicorn's own --reload stops its worker with CTRL_C_EVENT on Windows, which fails or hangs
when the server runs in the background without a console. Instead, this watches backend/app
with watchfiles and restarts a plain uvicorn process on changes.

Expects the backend directory as the working directory.
"""

import subprocess
import sys

from watchfiles import PythonFilter, watch

UVICORN_ARGS = ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"]


def start_server() -> subprocess.Popen:
    # Pass the log handles explicitly: a background process has no console to inherit them from.
    # CREATE_NO_WINDOW stops Windows from opening a console window for the server.
    return subprocess.Popen(
        [sys.executable, *UVICORN_ARGS],
        stdout=sys.stdout,
        stderr=sys.stderr,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def stop_server(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


if __name__ == "__main__":
    server = start_server()
    try:
        for changes in watch("app", watch_filter=PythonFilter()):
            changed = ", ".join(sorted(path for _, path in changes))
            print(f"Detected changes in {changed}, restarting backend...", file=sys.stderr, flush=True)
            stop_server(server)
            server = start_server()
    finally:
        stop_server(server)
