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

## Perception replay

Open the Perception tab or append `/#perception` to the simulator URL.
Switching views does not pause a simulated run. Replay only reads local
files. There is no connection from lane estimates to control commands.

Replay generation depends on lane_debug from branch
`7-linux---camera-line-detection`. Until that branch lands, build it in
its own checkout and pass `--binary /path/to/lane_debug` to prepare_replay.py.
The web app can also serve existing exports without building the binary.

Once both changes are available, build the perception targets using OpenCV
with imgcodecs and FFmpeg, the ONNX Runtime SDK, Python 3.9+ and ffprobe.
With the local Mac SDK already in place, run from the repository root:

```sh
cmake -S linux/perception -B linux/build/replay -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT="$PWD/linux/build/replay/sdk"
cmake --build linux/build/replay --target lane_debug --parallel 1
python3 web/prepare_replay.py
python3 web/test_replay.py
npm --prefix web/frontend run build
web/api/venv/bin/python web/simulate.py
```

The exporter selects the five December track clips listed in
`web/prepare_replay.py` from `ml/data_collection/captures`. It checks
each decoded frame against the source presentation timestamp list before
publishing the whole batch to ignored `web/build/replays`. Budget about
50 MiB for these clips. Pass --binary or --source for other build or source
locations. For a fresh run specify --output with a new path. Set
PACERBOT_REPLAY_DIR to the same directory for the simulator and tests.
Serve only the generated replay folder. The HTTP server never needs the
repository or the original recordings exposed as static files.

The viewer pairs a JPEG preview with a lossless PNG mask and measurements
by frame number. Playback uses the recorded timing and slows down if the
connection cannot keep up. Step, scrub or jump to the next candidate fit.
Download the CSV for zero-based frame numbers (the UI starts at 1).
Gold marks detector responses, white the image center, lime a candidate
boundary pair and its midpoint. The offset is normalized to half the frame
width, positive right. Heading is in image space. Missing fits have blank
geometry. The weak-fit warning below 25% is a display heuristic.

HSV uses the existing baseline. Experimental local contrast emphasizes
bright narrow ridges and samples 96 rows instead of 32. Compare the full
pipelines, not detector accuracy. Neither method runs a neural network.
The optional --model accepts trained binary-logit ONNX weights matching the
perception preprocessing contract. No weights are bundled.

Throughput uses mean decode + detector + geometry time for each pipeline,
excluding image writes and browser playback. ONNX inference is part of
detector time. Linux host readings are current thermal zone 0 and system
memory used (total minus available), sampled every three seconds. All other
metrics are from offline replay.
