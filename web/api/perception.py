"""Read-only, precomputed diagnostics. No links to the controller client."""
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


def board_stats():
    memory = temperature = None
    try:
        fields = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        total, available = (int(fields[key].split()[0]) for key in ("MemTotal", "MemAvailable"))
        memory = round((total - available) / 1024)
    except (OSError, KeyError, ValueError):
        pass
    try:
        temperature = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    return {"used_mib": memory, "thermal_zone_0_c": temperature}


def register(app: FastAPI):
    default = Path(__file__).resolve().parents[1] / "build/replays"
    folder = Path(os.getenv("PACERBOT_REPLAY_DIR", default))
    app.get("/api/board")(board_stats)
    if (folder/"index.json").is_file():
        app.mount("/replays", StaticFiles(directory=folder))
