"""Local macOS/Linux launcher. A per-checkout lock avoids signaling arbitrary PIDs."""

import fcntl
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import uvicorn

RUNTIME = Path(".runtime")
HOST = "127.0.0.1"


def acquire(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def stop(lock, port):
    if acquire(lock):
        print(f"No ReRoute launcher running on port {port} in this checkout.")
        return
    # A new process gets a new token, so a delayed request cannot stop a restart.
    token = lock.read().strip()
    if not token:
        raise SystemExit("ReRoute is starting. Retry ./stop.sh in a moment.")
    request = RUNTIME / f"stop-{port}-{token}"
    request.touch()
    try:
        for _ in range(300):
            if acquire(lock):
                print(f"ReRoute stopped on port {port}.")
                return
            time.sleep(0.1)
        raise SystemExit(
            "Shutdown is still pending. Check the server terminal for active requests."
        )
    finally:
        request.unlink(missing_ok=True)


def model_ready():
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=0.5) as response:
            return response.status == 200
    except OSError:
        return False


@contextmanager
def local_model(request):
    owned = None
    try:
        if (
            not Path(".env").exists()
            and not os.getenv("REROUTE_URL")
            and shutil.which("ollama")
            and not model_ready()
        ):
            with (RUNTIME / "ollama.log").open("a") as log:
                owned = subprocess.Popen(
                    ["ollama", "serve"],
                    env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"},
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            for _ in range(30):
                if request.exists() or owned.poll() is not None or model_ready():
                    break
                time.sleep(0.2)
        yield
    finally:
        if owned is not None and owned.poll() is None:
            owned.terminate()
            try:
                owned.wait(timeout=5)
            except subprocess.TimeoutExpired:
                owned.kill()
                owned.wait()


class DemoServer(uvicorn.Server):
    def __init__(self, port, request):
        super().__init__(
            uvicorn.Config(
                "reroute.web.app:app", host=HOST, port=port, timeout_graceful_shutdown=20
            )
        )
        self.request = request

    async def on_tick(self, counter):
        return self.request.exists() or await super().on_tick(counter)


def start(lock, port):
    if not acquire(lock):
        raise SystemExit(
            f"ReRoute is already running at http://{HOST}:{port}. To stop it, run PORT={port} ./stop.sh"
        )
    token = uuid4().hex
    lock.seek(0)
    lock.truncate()
    lock.write(token)
    lock.flush()
    request = RUNTIME / f"stop-{port}-{token}"
    # Reserve the socket before launching a model. Never take over a different service.
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, port))
        except OSError as exc:
            raise SystemExit(f"Cannot bind port {port}: {exc}. Try PORT=8787 ./start.sh") from exc
        with local_model(request):
            if not request.exists():
                print(
                    f"ReRoute at http://{HOST}:{port} · Ctrl+C here or PORT={port} ./stop.sh from another terminal.",
                    flush=True,
                )
                DemoServer(port, request).run(sockets=[listener])


def main():
    port = os.getenv("PORT", "8765")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise SystemExit("PORT must be between 1 and 65535")
    port = int(port)
    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME / f"server-{port}.lock").open("a+") as lock:
        lock.seek(0)
        if sys.argv[1:] == ["stop"]:
            stop(lock, port)
        elif sys.argv[1:] == ["start"]:
            # Uvicorn restores and re-raises termination signals after graceful shutdown.
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            try:
                start(lock, port)
            except KeyboardInterrupt:
                pass
        else:
            raise SystemExit("Use ./start.sh or ./stop.sh")


if __name__ == "__main__":
    main()
