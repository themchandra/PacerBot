# Offline lane replay

Build from the repository root with CMake 3.18+, a C++20 compiler, OpenCV
(core, imgproc, videoio with MP4 support, highgui) and the ONNX Runtime CPU
C/C++ SDK for your host architecture. Set the prefix to the directory containing
include/ and lib/. A Python wheel alone may lack the C++ headers.

```sh
cmake -S linux/perception -B linux/build/replay -DCMAKE_BUILD_TYPE=Release \
  -DONNXRUNTIME_ROOT=/path/to/onnxruntime
cmake --build linux/build/replay --parallel
replay=linux/build/replay/lane_replay
"$replay" --video track.mp4 --model lane.onnx --threads 2 \
  --output annotated.mp4 --metrics timings.csv
"$replay" --video track.mp4 --model lane.onnx --step
"$replay" --video track.mp4 --classical --limit 100 --metrics baseline.csv
```

This CMake project is independent of the controller, HAL, UART and camera.
No weights or video files are bundled. Use a fresh output name for each run.
By default replay processes all frames sequentially as fast as possible.
Use --overlay for a window, space to pause/resume, n to step and q/Esc to quit.
--step starts paused. --limit N stops after N frames. Headless runs omit
--overlay and --step. Export uses silent MPEG-4 video at the source nominal FPS.
For odd dimensions, export duplicates the last row or column to reach an even
size. Measurements always refer to the original image.

Both lane_replay and lane_debug report an error if decoding ends before the
frame count reported by the video backend. Discard partial outputs after an
error. This check depends on accurate frame counts and cannot detect every
damaged recording. Intentional stops such as --limit or quitting the overlay
are allowed.

## Model contract

One fixed FP32 RGB NCHW input, batch 1, one FP32 output. The image is
resized directly to model dimensions without letterboxing. Output shape
selects the decoder. Confirm training preprocessing matches before use.

* Binary segmentation takes RGB in [0,1] and emits [1,1,H,W] marking logits
  (threshold > 0). Use --probabilities for probabilities (threshold > 0.5).
* UFLD **v1 TuSimple** takes [1,3,288,800] with ImageNet mean/std and
  emits [1,101,56,4]. This uses the 56 TuSimple row anchors and softmax
  expectation over 100 position bins. UFLD v2 uses a different decoder.
* --classical replaces inference with a bright, low-saturation HSV mask.
  It still uses the same linked executable and requires the runtime library.

Yellow indicates detected markings. At 75% image height, the nearest
marking on each side of the white image center must have at least 8% frame
width between them. Green shows the pair and midpoint. Offset equals
(midpoint - image center) / half width, positive to the right. Missing
pairs yield valid=0 and an empty offset. This single-row heuristic is for
inspection. A valid pair does not measure accuracy or imply safe steering.

## Measurements and tests

CSV frame numbers start at zero. video_ms is nominal frame time derived
from FPS, not the original presentation timestamp for variable-rate videos.
processing_ms covers decoding through lane estimation. Overlay FPS is its
per-frame reciprocal. The trailing CSV columns time annotation (draw_ms),
MP4 writer open/write (write_ms), and process CPU time across all threads
from decode through any drawing and writing (cpu_ms). These exclude display
waits, CSV I/O and final encoder flush. Wall throughput also includes visualization, pauses,
CSV and encoding. Inference percentiles include the first run and exclude
model loading. For throughput tests omit display and file outputs.

For a synthetic MP4 and ONNX smoke test, install numpy, opencv-python and
onnx in a Python environment and run:

```sh
python3 linux/tests/replay_smoke.py linux/build/replay/lane_replay
python3 linux/tests/segmentation.py linux/build/replay/lane_replay
ctest --test-dir linux/build/replay --output-on-failure
# Requires the ffmpeg command for generating test videos
python3 linux/tests/replay_io.py linux/build/replay/lane_replay linux/build/replay/lane_debug
```

These tests cover signed offsets, missing and ambiguous markings, segmentation
thresholds, timing records, truncated recordings, odd dimensions and overwrite
protection.

### Headless Linux comparison

On the Radxa, build with `cmake --build linux/build/replay --parallel 1`.
Use a normal SSH shell with CPU topology visible under /sys. With Python
3.11+ and at least 130 frames, run from the repository root:

```sh
inputs="$HOME/pacerbot-data/benchmark-v1"
python3 linux/tests/replay_benchmark.py linux/build/replay/lane_replay \
  --video "$inputs/example.mp4" --model "$inputs/ufld_v1_tusimple_res18.onnx" \
  --warmup 10 --frames 120 --cool-to 70 --destination linux/build/ufld-01
```

The destination must be new. Each process starts at frame 0. Use summary.csv
for warmed results (frames 10–129 here), not the executable's all-frame stdout.
The first four passes vary ORT intra-op threads only; the last exports an MP4
at the fastest processing setting. Raw CSVs and video include warm-up.
inputs.sha256 identifies the executable and both inputs.
The harness prints elapsed time and sensor readings every minute while replay
runs. Per-frame CSV output is buffered and can appear empty until the pass ends.

* Stage times are means except nearest-rank p50/p95/p99 for inference.
  inference_fps is 1000 / mean Session::Run time, not a separate model-only loop.
  processing_fps includes decode and detection; pipeline_fps adds draw and write.
* cpu_pct uses warmed process CPU time divided by timed pipeline duration
  (100% = one core; OpenCV and codec workers also count). Peak RSS in MiB
  covers the entire process including model loading.
* Thermal CSVs sample the RK3566 SoC sensor, policy0 clock and cap, CPU
  cooling state, system available RAM and swap usage about every 250 ms
  across the process lifetime. Swap occupancy includes other processes and
  does not by itself measure paging activity. A lower clock
  alone is not proof of throttling. Optional --cool-to waits up to 120 seconds
  before each pass for the requested temperature and inactive CPU cooling;
  check start_C for differences. No governor or thermal settings are changed.

### Optional segmentation geometry

Use `--geometry` on a binary model or the classical mask. `--target 0.7`
also enables it and biases association toward 70% of frame width. Without
these flags the original estimator is unchanged. New trailing fields:
geometry_ms (additional fit time; postprocess_ms still includes legacy scan),
heading_rad (positive rightward looking up the image), curvature (inverse
frame heights), confidence (support/residual heuristic), sample_y (pixels).
With geometry enabled, missing estimates have valid=0 and confidence=0.
Offset, heading, curvature and sample_y stay blank. Confidence measures fit
support and residuals and does not establish steering accuracy.

Binary replay accepts `--threshold P` (0 < P < 1, default .5), in probability
units even for logits. Comparison is strict; logits use log(P/(1−P)).
Pass `--geometry` to replay_benchmark.py to time the additional fit. Install
Python onnx for automatic input-shape logging.

### Offline debug export

Build the lane_debug target with OpenCV imgcodecs. Run
`linux/build/replay/lane_debug recording.mp4 NEW_FOLDER [binary-logits.onnx]`
to export per-frame previews, masks and CSV measurements. Local contrast
is experimental and can pick up shadows. Compare it with the HSV baseline
before interpreting candidate fits.
