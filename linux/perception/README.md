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
per-frame reciprocal. Wall throughput also includes visualization, pauses,
CSV and encoding. Inference percentiles include the first run and exclude
model loading. For throughput tests omit display and file outputs.

For a synthetic MP4 and ONNX smoke test, install numpy, opencv-python and
onnx in a Python environment and run:

```sh
python3 linux/tests/replay_smoke.py linux/build/replay/lane_replay
```

The test checks signed offsets, missing markings, timing records, output
frame count and overwrite protection on both segmentation and HSV paths.
