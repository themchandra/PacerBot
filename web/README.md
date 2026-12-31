# PacerBot web simulator

Use the dashboard to try a run, change pace and check telemetry without
connecting a vehicle. React sends HTTP requests to FastAPI, which talks to
the C++ simulator over a private Unix socket. All state lives in memory.
The emergency stop affects only the simulator.

## Requirements

Run these commands from the project root on macOS or Linux. The C++17
simulator has its own CMake project. It links no HAL, UART or perception code.
Use CMake 3.18+, nlohmann/json headers, Node with npm and Python 3.9–3.11.
For the headers use Homebrew's nlohmann-json or Debian's nlohmann-json3-dev.
A local copy also works with -DJSON_INCLUDE=/directory/containing/nlohmann.

## First build

```sh
cmake -S linux/simulation -B build/simulation -DCMAKE_BUILD_TYPE=Release
cmake --build build/simulation --parallel 1
npm --prefix web/frontend ci
npm --prefix web/frontend run build
python3 -m venv web/api/venv
web/api/venv/bin/python -m pip install -r web/api/requirements.txt
```

## Test and launch

The tests start their own simulator and HTTP server. After they pass,
the second command launches a fresh session for your browser.

```sh
web/api/venv/bin/python web/test_simulation.py
web/api/venv/bin/python web/simulate.py
```

Open http://127.0.0.1:8000 and look for **Connected** and **Idle**.
The launcher starts a private simulator and serves the compiled React app
and FastAPI on one loopback port. Ctrl+C closes both. To change the port,
append `--port 18573` and open http://127.0.0.1:18573 instead.

## Try a lap

1. Enter `6:00` in **Target pace** and click **Set pace**. The status
   changes to **Ready**. The input accepts 2:00 through 60:00 min/km.
2. Click **Start**. At 6:00 min/km the speed is 10 km/h. The track shows
   progress around a 400 m lap. One full lap at this pace takes 2:24.
3. Change the pace to `5:00` and click **Set pace** again. Speed changes
   immediately to 12 km/h. Previously recorded distance stays intact.
4. Click **Stop**. The counters freeze and speed returns to zero. Press
   **Start** to resume the same session.
5. Click **Emergency stop**. Controls stay locked even after a page reload.
   Restart the launcher to clear the latch and reset the counters.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Start is disabled | Set a pace first. Check the connection and emergency-stop status. |
| Offline or Stale | The UI hides old readings and disables commands. Check that the launcher is still running and the correct port is open. |
| Missing frontend or simulator | Run the build commands above from the repository root. |
| Port already in use | Choose another port with `--port`. |

For frontend development, keep the launcher on port 8000. In another
terminal run `npm --prefix web/frontend run dev` and open
http://127.0.0.1:5173. Vite forwards API requests to the launcher.

## Radxa via SSH

Build the frontend on the Mac. A simulation-only copy on the board needs
the following files and directories, preserving their relative paths.

- `web/api/*.py` and `web/api/requirements.txt`
- `web/simulate.py`, `web/test_simulation.py` and `web/frontend/dist/`
- `linux/simulation/` and `linux/tests/test_ipc.py`
- `linux/app/include/controller_server.h` and `linux/app/src/controller_server.cpp`

Build the simulator natively with the
same CMake commands. Use a private Python environment on the board.
Run web/test_simulation.py with that interpreter for a headless check.
For a directory using a private armdeps Python dependency folder:

```sh
# On the Mac, substitute the actual simulation directory.
ssh -t -o ExitOnForwardFailure=yes -L 127.0.0.1:18547:127.0.0.1:18547 radxa \
  'cd ~/SIMULATION_DIRECTORY && PYTHONPATH="$PWD/armdeps" python3 -B web/simulate.py --port 18547'
```

Visit http://127.0.0.1:18547 on the Mac. Do not expose this development
server on the network. See [IPC details](api/README.md).
