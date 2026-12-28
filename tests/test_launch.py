import os
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.request import urlopen

import pytest

from reroute import launch


def test_stop_signal_is_specific(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "RUNTIME", tmp_path)
    with (tmp_path / "lock").open("w+") as holder, (tmp_path / "lock").open("r") as control:
        assert launch.acquire(holder)
        holder.write("example")
        holder.flush()
        with pytest.raises(SystemExit, match="already running"):
            launch.start(control, 8765)

        def release():
            for _ in range(100):
                if (tmp_path / "stop-8765-example").exists():
                    break
                time.sleep(0.01)
            holder.close()

        worker = threading.Thread(target=release)
        worker.start()
        launch.stop(control, 8765)
        worker.join()
        assert not (tmp_path / "stop-8765-example").exists()
    with (tmp_path / "lock").open("r") as control:
        launch.stop(control, 8765)


@pytest.mark.parametrize("existing", [True, False])
def test_model_ownership(existing, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REROUTE_URL", raising=False)
    monkeypatch.setattr(launch, "RUNTIME", tmp_path)
    monkeypatch.setattr(launch.shutil, "which", lambda name: name)
    monkeypatch.setattr(launch, "model_ready", iter([existing, True]).__next__)
    events = []

    class Model:
        def __init__(self, *args, **kwargs):
            events.append("spawn")

        def poll(self):
            return None

        def terminate(self):
            events.append("terminate")

        def wait(self, timeout):
            events.append("wait")

    monkeypatch.setattr(launch.subprocess, "Popen", Model)
    with launch.local_model(tmp_path / "stop"):
        pass
    assert events == ([] if existing else ["spawn", "terminate", "wait"])


def test_launch_and_foreign_port(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REROUTE_URL", "http://localhost:11434/v1")
    monkeypatch.setattr(sys, "argv", ["launch", "start"])
    monkeypatch.setattr(launch.signal, "signal", lambda *_: None)
    monkeypatch.setattr(launch.DemoServer, "run", lambda self, sockets: None)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setenv("PORT", str(s.getsockname()[1]))
        with pytest.raises(SystemExit, match="Cannot bind"):
            launch.main()
    launch.main()
    monkeypatch.setattr(sys, "argv", ["launch", "stop"])
    launch.main()


def test_interrupt_and_restart(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
    env = {
        **os.environ,
        "PORT": port,
        "REROUTE_URL": "http://127.0.0.1:11434/v1",
        "REROUTE_HOME": str(tmp_path),
    }
    for mode in ("interrupt", "stop"):
        p = subprocess.Popen([sys.executable, "-m", "reroute.launch", "start"], env=env)
        try:
            for _ in range(150):
                assert p.poll() is None
                try:
                    with urlopen(f"http://127.0.0.1:{port}/demo", timeout=0.5) as response:
                        assert response.status == 200
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail("server never became ready")
            if mode == "interrupt":
                p.send_signal(signal.SIGINT)
            else:
                subprocess.run(["./stop.sh"], env=env, check=True, timeout=15)
            assert p.wait(timeout=10) == 0
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
