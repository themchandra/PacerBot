"""Serve the built UI and API with a private, hardware-free simulator."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web/api"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    binary = ROOT / "build/simulation/pacerbot_sim"
    if not binary.is_file() or not (ROOT / "web/frontend/dist/index.html").is_file():
        parser.error("Build the simulator and frontend first. See web/README.md")
    with tempfile.TemporaryDirectory(prefix="pb-", dir="/tmp") as folder:
        path = Path(folder) / "sim.sock"
        os.environ.update(ROBOT_CONTROLLER_SOCKET=str(path), USE_MOCK_TELEMETRY="false")
        import uvicorn
        from main import app
        with subprocess.Popen([binary, path]) as sim:
            try:
                for _ in range(100):
                    if sim.poll() is not None:
                        raise RuntimeError("Simulator exited before startup")
                    if path.is_socket():
                        break
                    time.sleep(.02)
                else:
                    raise TimeoutError("Simulator socket unavailable")
                uvicorn.run(app, host="127.0.0.1", port=args.port)
            finally:
                sim.terminate()


if __name__ == "__main__":
    main()
