# PacerBot web simulator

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

## Run and test

```sh
web/api/venv/bin/python web/test_simulation.py
web/api/venv/bin/python web/simulate.py
```

Open http://127.0.0.1:8000 and set a pace before pressing Start.
The launcher starts a private simulator and serves the compiled React app
and FastAPI on one loopback port. Ctrl+C closes both. Use --port to change
the port. For UI development run npm --prefix web/frontend run dev in a
second terminal and open http://127.0.0.1:5173 while the API uses port 8000.

The display uses 400 m laps, instantaneous speed changes and a monotonic
clock. Running time and distance accumulate across stops. Changes in pace
apply from the instant the controller receives them. Stop is idempotent.
Emergency stop latches across browser and API reconnects. Restart the C++
simulator to begin a fresh idle session. There is no hardware safety function.

## Radxa via SSH

Build the frontend on the Mac. A simulation-only copy on the board needs
web/api/*.py, web/simulate.py, web/test_simulation.py, web/frontend/dist,
linux/simulation, linux/app/include/controller_server.h and
linux/app/src/controller_server.cpp. Build the simulator natively with the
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
