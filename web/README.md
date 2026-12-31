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

## Perception replay

Open the Perception tab or append `/#perception` to the simulator URL.
Switching views does not pause a simulated run. Replay only reads local
files. There is no connection from lane estimates to control commands.

### Build and export

Complete **First build** above. If you already built the dashboard for #37,
run `npm --prefix web/frontend run build` again to include the replay tab.
Install ffprobe (part of FFmpeg) and the [perception dependencies](../linux/perception/README.md),
including a C++20 compiler, OpenCV with MP4 and image codec support and the
ONNX Runtime CPU SDK. Replace the SDK path with the directory containing
`include/` and `lib/`. The SDK is required even when you skip model inference.

From the repository root, put your MP4s directly in
`ml/data_collection/captures` and run the following commands.

```sh
cmake -S linux/perception -B linux/build/replay -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT=/path/to/onnxruntime
cmake --build linux/build/replay --target lane_debug --parallel 2
python3 web/prepare_replay.py
python3 web/test_replay.py
web/api/venv/bin/python web/simulate.py
```

The exporter reads every MP4 in filename order, skips subdirectories and
publishes the complete batch to `web/build/replays`. Choose a new output
directory for each batch. If you have recordings elsewhere or want to
compare a trained binary-logit ONNX model, use this example instead.
Replace the source and model paths. Omit `--model` for the two baselines.

```sh
clips=/path/to/recordings
out="$PWD/web/build/track-session"
python3 web/prepare_replay.py --source "$clips" --output "$out" --model /path/to/paint.onnx
python3 web/test_replay.py --source "$clips" --output "$out"
PACERBOT_REPLAY_DIR="$out" web/api/venv/bin/python web/simulate.py
```

Use `--binary` if you built `lane_debug` elsewhere. Allow at least 1 GiB of
free space before export. The 3,400-frame December 29 batch with three
detectors used about 203 MiB. The test checks clip names, source timestamps,
CSV measurements and SHA-256 checksums for every preview and mask. Rebuild
older exports in a fresh directory if the test reports missing `images.json`.

### Inspect a recording

1. Open http://127.0.0.1:8000/#perception and select a **Recording**.
2. Pick a **Detector**. Compare local contrast and HSV on the same frame.
   The model filename appears as a third option if you supplied weights.
3. Switch between **Original**, **Mask** and **Overlay**. Gold marks detector
   responses, white marks the image center and lime marks a candidate pair
   and its midpoint. Original works even if a mask is missing.
4. Press **Play**, scrub, step a frame or choose **Next fit** to inspect a
   candidate. Playback follows recorded timestamps and may slow down if
   the connection cannot keep up.
5. Use **Download frame metrics** for the selected clip. Frame 1 in the
   viewer corresponds to frame 0 in the CSV. Press Ctrl+C to stop the server.

If no recordings appear, check that the replay directory contains
`index.json` and restart the launcher with that directory. For Radxa playback
you can copy just the generated batch alongside the simulator setup above.
Only point `PACERBOT_REPLAY_DIR` at an export directory. The server makes
its contents available to the browser.

### Read the measurements

Offset is normalized to half the frame width and positive to the right.
Heading is in image space. Missing fits leave geometry fields blank.
Confidence describes geometric consistency. The weak-fit warning below
25% is a display heuristic. Shadows can produce convincing false positives,
so a fit alone cannot establish steering accuracy.

Local contrast emphasizes bright narrow ridges and samples 96 rows.
HSV and ONNX sample 32. Throughput uses mean decode + detector + geometry
time for each pipeline, excluding image writes and browser playback.
ONNX inference is included in detector time. Linux host readings show
current thermal zone 0 and system memory used (total minus available)
every three seconds. All other metrics come from offline replay.
