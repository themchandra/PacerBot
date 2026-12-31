[Mac pilot and manual annotation guide](PILOT.md) · [Mask protocol](ANNOTATION.md)

The report below records the earlier Radxa investigation. For current
Mac setup and training use the pilot guide. The optional scripts/radxa
test helper also needs the Linux perception branch in the checkout.

# Phase 2 engineering report — offline track paint segmentation

## Decision and verification boundary

Use PaintNet as the first experiment, not as a deployed detector. It keeps
spatial detail with shallow skip connections, uses simple operators, and
predicts visible paint, **not** a lane ID or steering. Fit geometry separately.
The current bottleneck for accuracy is independent labeled track footage.
No captures, motor operations, uploads, system changes, training, Git commits
or UFLD experiments were performed. Phase 1 results remain intact.

**Verified here:** streaming inventory on the actual directory, candidate
index and contact sheet, real augmentation preview, synthetic PNG extraction
and resume, approval protection, validation, grouped assignment, calibration
list generation on fixtures, synthetic geometry, C++ binary replay, ONNX
inspection, synthetic benchmark pipeline and an untrained topology probe.
**Not verified:** Mac Torch execution, optimization/convergence, Torch-to-ORT
parity, real labels, generalization, sustained trained throughput, conversion,
NPU memory/latency and hardware integration. The original capture.py and
other camera capture scripts were not present on this branch; no replacement
was added. All generated data remains local.

## Recorded data and resource limits

Radxa Zero 3W, Debian ARM64, OpenCV 4.6, ORT C++ 1.22.0, local ONNX 1.17.
Initial available RAM 1,064 MiB of 1,978; swap occupied 448 MiB; SoC about
66 °C, 1.8 GHz and cooling states zero. Initial disk **360 MiB free**, already
below the 1 GB floor. No bulk extraction, new environments, heavyweight
installs or long benchmarks. Workstation extraction is intentional; storage
guard checks free space before each image. Single-job build; board sensors
monitored around checks. Swap occupancy is system-wide, not a paging rate.

Local outputs under `~/pacerbot-data/datasets/phase2/`:

| File | Meaning |
|---|---|
| inventory.json | Relative sources, SHA-256, native ffprobe metadata, codec, size, duration, rate, decoded count, sampling statistics and quality means |
| manifest.json | **Index only**, 120 planned native PNGs, zero materialized real training PNGs, zero approved masks, zero assigned splits |
| contact.jpg | 13 rows sorted by source; beginning, midpoint and end. Labels are filenames, not ground truth |
| augment.jpg | 164910 first frame at 320×240 plus five seeded variants; original upper left |
| fixture-01/ | Brightness-fixture harness sweep, hashes, thermal logs, CSV and small export |
| untrained-shape.onnx, shape-01/ | Random-weight graph and raw two-thread probe CSVs; not for inference decisions |

13/13 H.264 MP4s readable, 640×480, 12.85–13.15 nominal FPS,
**1,685 frames, 129.80 seconds** summed container duration. All matched
reported counts; this is not forensic bitstream verification. At 0.4 s
minimum separation (six frames here), 284 samples yielded 120 candidates,
164 rejected by thumbnail similarity and no further exact rejects. These are
heuristic rejections, not 164 proven duplicate scenes. No quality cutoff.
Across recordings, sampled mean grayscale levels ranged 23–93/255, contrast
22–50 gray levels, Laplacian variance 36–757, dark pixels (≤5) 0–40.93%,
bright pixels (≥250) 0–1.94%. Texture and sensor noise also increase Laplacian
variance. These statistics do not establish sharpness or lighting labels.

| Filename time suffix | Indexed | Contact-sheet observations, not frame labels |
|---|---:|---|
| 152730, 152823, 152902 | 56 | Indoor atrium, furniture, ceiling, camera motion; not useful positives |
| 164646, 164739 | 29 | Dim covered walkway, strong light sources, person and deep shadows |
| 164910, 164951 | 3 | Forward track under lamps at dusk, long shadows and converging faint paint |
| 165027, 165046, 165155 | 27 | Steep downward view, equipment/shadow, little forward context, occasional lines at top |
| 210604, 213055, Dec 13 144117 | 5 | Desk and electronics, large illumination change |

Only **30 candidates from five likely track clips**. Review all five clips
before accepting the shortlist: an average difference over the entire image
can miss a changing thin line. Do not let unrelated backgrounds dominate.
Use confirmed no-paint track frames as negatives. The 320×240 preview retains
near stripes, but far paint becomes faint; a two-pixel source stroke maps to
one pixel and a one-pixel stroke may disappear under nearest mask sampling.
Compare foreground retention, precision/recall and latency at 320×240 vs
another 4:3 multiple of eight (e.g. 416×312) after annotation. No quantified
thin-line recall yet.

## Reproduction and transfer

Run from the repository root unless noted. Python 3.11+, NumPy, OpenCV with
MP4, and ffprobe on PATH for inventory. On Radxa use system Python with
the existing isolated ONNX dependency path **only for ONNX tasks**:

    D=$HOME/pacerbot-data/datasets/phase2
    V=ml/data_collection/captures
    python3 ml/prepare.py "$V" "$D" --dry-run
    # Index / refresh only; use a new root for a different sampling policy.
    python3 ml/prepare.py "$V" "$D"
    python3 ml/augment.py "$V/video_20261211_164910.mp4" "$D/augment-new.jpg"
    python3 ml/test_phase2.py
    python3 ml/cost.py

The sampler sequentially grabs video frames, retrieves only selected rows
of time and contact targets, and retains small thumbnails, not full videos.
Timestamps are frame/FPS, not VFR PTS. Stable IDs combine a video hash prefix
and zero-based frame number. Exact decoded BGR hashes protect pairing;
near rejection uses mean absolute BGR distance on 32×24 thumbnails (default
4, zero disables). Candidate order is sorted and deterministic for the same
decoder. Atomic JSON checkpoints after each recording; rerun with the same
source root after interruption. Existing IDs, metadata and masks survive;
new recordings append up to --limit (total, not per recording). Existing
entries are not pruned. Full scans refresh metadata and the contact sheet.
Use separate datasets for different source roots. A different decoder can
round pixels differently: use a fresh Mac dataset before labeling, **not**
an edited copy of the Radxa index. Keep its decoder and source archive fixed.

Suggested transfer only, **run on Mac**, substituting the SSH alias; use
a new destination, and merge source manually if a checkout already exists:

    BOARD=radxa@radxa.local
    mkdir -p ~/pacer-phase2/ml ~/pacer-phase2/linux/{perception,tools,tests} ~/pacerbot-data/recordings
    cd ~/pacer-phase2
    for ext in py json md txt; do scp "$BOARD:PacerBot/ml/*.$ext" ml/; done
    scp "$BOARD:PacerBot/linux/perception/*" linux/perception/
    scp "$BOARD:PacerBot/linux/tools/lane_replay.cpp" linux/tools/
    scp "$BOARD:PacerBot/linux/tests/*.py" "$BOARD:PacerBot/linux/tests/geometry.cpp" linux/tests/
    scp "$BOARD:PacerBot/ml/data_collection/captures/*.mp4" ~/pacerbot-data/recordings/
    scp "$BOARD:pacerbot-data/datasets/phase2/*.jpg" ~/pacerbot-data/

No board SDK, old weights, or build tree needed on Mac. Mac setup (Python
3.11 with ffprobe installed; e.g. Homebrew ffmpeg if missing):

    cd ~/pacer-phase2
    python3.11 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r ml/requirements-mac.txt
    python ml/test_phase2.py
    D=$HOME/pacerbot-data/datasets/track-v1
    mkdir -p "$D/drafts" ~/pacerbot-data/track
    cp ~/pacerbot-data/recordings/video_20261211_16{4910,4951,5027,5046,5155}.mp4 ~/pacerbot-data/track/
    python ml/prepare.py ~/pacerbot-data/track "$D" --interval .4 --diversity 4 --limit 400 --extract

The copy selects only the five likely track clips on Mac; keep future files
in the same track tree. Use a fresh root with --diversity 0 for a denser
review. Follow [annotation protocol](ANNOTATION.md) for each selected image.
Edit descriptive fields in manifest.json, never IDs, hashes or paths. Give
related sessions a common recording_session or manual group string. Mark
these five as one provisional session unless evidence indicates otherwise.
Known setup/location/lighting can be additional grouping keys. The algorithm
unions shared keys transitively, shuffles components by seed and fills largest
remaining sample deficits. Ratios are approximate. Unknown keys do not link
unrelated recordings. Never treat a random frame split as validation.

    # Only after acquiring at least two independent groups:
    python ml/review.py "$D" split --keys recording_session group --ratios 8 2 0 --seed 17
    python ml/review.py "$D" audit --keys recording_session group
    # If required add camera_setup_id location lighting to BOTH commands.

The tool rejects too few components and won't reassign existing splits.
For incremental additions assign new rows to their existing group's split
manually or version the manifest and regroup before training. Reserve entire
future sessions for test (e.g. 7 2 1 on sufficient independent groups).
There is **no independent test set today**. Do not reuse test data for model
selection, calibration or threshold tuning.

## Architecture decision (analytical estimates, not board benchmarks)

One MAC is one multiply-accumulate. Weight sizes below are decimal FP32/INT8
payload estimates, not serialized binaries. Activation examples are single
tensors, not peak memory. CPU depthwise speed depends on kernels and bandwidth.

| Candidate | Scale and compute | Spatial, training and deployment tradeoff |
|---|---|---|
| [MobileNetV3 Small](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.mobilenet_v3_small.html) + decoder | Reference **classifier** 2.54M, 10.2/2.54 MB, published 0.06 GFLOPS at 224²; stripping head and decoder choice change both. Early 160×120×16 ≈1.23 MB FP32 | Pretraining attractive for few labels, but coarse final stride needs shallow skips; squeeze/excitation and hard-swish need compiler/INT8 checks. More dependencies and tuning. |
| [Small U-Net](https://arxiv.org/abs/1505.04597) variant | Two dense 3×3 per level 16/32/64, max pool, nearest up + concat and reverse 32/16, 1×1 head: 117,952 kernel weights, 0.47/0.118 MB, 2.16G MAC. Full 48-channel concat 14.75 MB | Good localization, easy training/export and ordinary Conv, but expensive full-resolution layers and memory traffic. No assumed pretrained weights. |
| [Fast-SCNN](https://arxiv.org/pdf/1902.04502) | Paper 1.11M (~4.44/1.11 MB); 1/8 detail branch 40×30×64 ≈0.31 MB; deep low-resolution context. Exact binary variant MACs not measured | Designed for efficiency but early downsampling threatens narrow strokes. Pooling, fusion and non-divisible stride-32 dimensions complicate export. More moving parts; no pretrained dependency assumed. |
| **PaintNet** | 11,986 trainable scalars, ~48/12 KB, 67.36M conv MAC. Largest concat 320×240×15 = 4.61 MB FP32 | Simple depthwise + pointwise Conv, BN/ReLU, concat, nearest upsample. Small and maintainable, no pretrained prior. May underfit or follow brightness rather than paint. |

[Cost calculator](cost.py) counts k²×Cin×Cout/groups per output position,
excluding BN, copies and resize. Default stem 160×120×12, then 80×60×24 and
40×30×48. Two context blocks, quarter and half skips, then concatenate the
original RGB at full size to refine edges. Final refinement alone costs
24.19M MAC. Quantization may affect weak edges and differently scaled skip
features. Validate, don't assume a tiny parameter count means a tiny runtime.

## Train, inspect, export (Mac; not run here)

    RUN=$HOME/pacerbot-data/results/paint-01
    python ml/train.py "$D" "$RUN" --config ml/config.json --device mps
    # After interruption only:
    python ml/train.py "$D" "$RUN" --resume --device mps
    python ml/train.py "$D" "$RUN" --evaluate val --device mps
    python ml/export.py "$RUN/paint.onnx" --checkpoint "$RUN/best.pt" --opset 13
    python ml/export.py "$RUN/paint.onnx"
    # Once frozen and with a truly reserved split:
    python ml/train.py "$D" "$RUN" --evaluate test --device mps

Use --device cpu or cuda as appropriate. New run directories only; retain
config, manifest, environment versions and approved masks together. Resume
restores model, optimizer, scheduler, history and epoch-derived seeds;
device kernels may not be bitwise deterministic. Do not edit data mid-run.

Before training, each split must still contain both paint and background
after masks are resized to model resolution. If thin markings disappear,
inspect the labels and choose a suitable input resolution before training.
Individual frames may still be reviewed negatives.

Each checkpoint records a fingerprint of the image IDs, dimensions,
decoded image and mask contents, and split assignments. Resume and evaluation
require the same frozen dataset, including any reserved test split. If the
fingerprint differs, restore the original snapshot or start a new run.
Older checkpoints without a fingerprint still support ONNX export but
cannot be resumed or evaluated with this version.

AdamW, LR .001 cosine decay, batch 8, up to 60 epochs, patience 10, best
validation foreground IoU. Weighted BCE (positive factor 3) plus smoothed
soft Dice over valid pixels. Empty truth still penalizes false positives;
ignored pixels contribute to neither term. Adjust weight on validation only.
Metrics are micro counts and per-image IoU, Dice/F1, precision, recall and
FPR. Undefined denominators are null, not perfect scores. Preview rows:
input/truth/prediction, heatmap/overlay/errors (green TP, red FP, blue FN,
gray ignored). Validation has no random augmentation. Training flips, mild
affine jitter, tint/gamma/gain, shadow band, noise, defocus or motion blur
and JPEG artifacts are controlled in config.json; masks follow geometry
only, nearest interpolation with ignored padding. Disable flips if handed
track cues become important. Synthetic shadows do not reproduce wet glare.

Contract: independent direct bilinear resize of decoded BGR, convert RGB,
divide by 255 once, FP32 NCHW [1,3,240,320] → raw logits [1,1,240,320].
Width and height must be multiples of eight. Export validates with ONNX
checker and compares identical seeded tensors on CPU ORT with Torch
(rtol 1e-4, atol 1e-5); use only after successful comparison. Threshold
strictly above log(p/(1-p)), default p=.5; probabilities use >p directly.
Resize the binary output to source by nearest neighbor. Use the same
threshold for evaluation and replay. No ImageNet normalization for PaintNet.

## Geometry, regression and timing

[Estimator](../linux/perception/geometry.cpp) operates on 8-bit binary masks.
Use --geometry to replace only the final pair and offset, or --target 0.7
for a lane expected near 70% width. C++ Region exposes normalized top,
bottom, target, gate and row count. Across 32 rows it finds horizontal paint
runs, rejects broad blobs and isolated points, selects consecutive boundaries
nearest the **expected pair center**, and rejects near ties. It fits separate
quadratic x(y) curves by SVD, trims joint residuals twice, and requires at
least six supported rows spanning 13% height. This allows varying perspective
width. Use the lower quartile from the bottom of the observed support
(index 75% in top-to-bottom order), not an extrapolated bumper estimate.
Left/right pixel positions and normalized offset 2×center/width−1 are
positive toward image right for displacement. Heading is atan of rightward
slope looking upward; curvature is signed second derivative corrected for
aspect and slope, in inverse frame heights. Neither is a calibrated vehicle
quantity. Confidence is row coverage times exponential residual penalty,
not probability. Invalid means absent offset, heading and curvature, not
a centered robot. One side alone is insufficient. Broken paired sections can
suffice; sparse single-pixel paint at high resolution can be rejected.

This is stateless. Use an external prior for noncentral lanes; the gate can
reject a jump but cannot track identity through intersections or missing
internal stripes. Two unrelated stripes may still form a plausible pair.
No temporal tracker, physical calibration, navigation or actuation. Evaluate
against manually marked centers before considering any downstream use.

Radxa regression commands from repository root (reusing installed SDK):

    export OPENBLAS_NUM_THREADS=1
    export PYTHONPATH=$PWD/linux/build/replay-deps/python
    cmake -S linux/perception -B linux/build/replay -DCMAKE_BUILD_TYPE=Release \
      -DONNXRUNTIME_ROOT="$PWD/linux/build/replay-deps/onnxruntime-linux-aarch64-1.22.0"
    cmake --build linux/build/replay --parallel 1
    ctest --test-dir linux/build/replay --output-on-failure
    R=linux/build/replay/lane_replay
    python3 linux/tests/replay_smoke.py "$R"
    python3 linux/tests/segmentation.py "$R"
    python3 ml/export.py linux/build/replay-fixtures/mean.onnx
    python3 linux/tests/paint_fixture.py "$HOME/pacerbot-data/untrained-new.onnx"

Results on this board:

* Release build and CTest 1/1 passed. [Synthetic tests](../linux/tests/geometry.cpp)
  cover 160×120, 320×240 and 640×480, straight/shifted, width limits,
  convergence, bend, tilt, target selection among neighbors, prior gate,
  missing sides, upper-only, interrupted paint, noise, blobs, transverse and
  intersecting lines. Check sign/magnitude to 0.035 tolerance, finite
  derivatives, confidence and bounds. Not a test of physical heading,
  temporal tracking or model quality.
* Existing five-frame replay test passed both HSV and segmentation paths,
  signed offsets, invalid/blank fields, export count and overwrite refusal.
  New seven-frame color tests passed logits and probabilities including
  custom thresholds, RGB sensitivity, [0,1] scale, NCHW, low-res mask
  resizing, blank and solid frames. Five lightweight Python cases passed,
  one Torch gradient case skipped. Python files compiled; git diff --check clean.
* 1–4 thread brightness sweep and export verified metrics plumbing only.
  On a **different**, untrained shape-only [fixture](../linux/tests/paint_fixture.py)
  with identity BN omitted, no biases, random weights, 320×240 synthetic
  video, two CPU threads, one warm-up + four measured: inference mean
  **83.30 ms**, p50 79.44, p95 94.11; decode 0.99, preprocessing 1.08,
  mask postprocess including original scan 0.43, extra geometry 0.27 ms.
  Processing 11.62 FPS, no drawing/encoding, 197% process CPU (100% per
  core), peak RSS 110.4 MiB. Sampled SoC 70–76.9 °C, no observed cooling
  intervention, minimum cap 1.8 GHz. Four frames cannot establish a tail
  distribution, sustained speed, or accuracy. These fixtures ran before
  adding adjustable cutoff; default semantics retained and retested.
* End-of-regression disk 352 MiB free, 1,064 MiB RAM available, 438 MiB
  swap occupied. Last test sampled 81.7 °C; no further intensive runs.
  Restore space before further board development. No files purged.

After restoring storage and verifying the Mac export, **suggested, not run**:

    # Mac; choose a new filename
    scp "$RUN/paint.onnx" "$BOARD:pacerbot-data/paint-01.onnx"
    # Radxa, from repo with R and PYTHONPATH above
    V=ml/data_collection/captures/video_20261211_165155.mp4
    M=$HOME/pacerbot-data/paint-01.onnx
    "$R" --video "$V" --model "$M" --threshold .5 --geometry --threads 2 --limit 10 \
      --metrics "$HOME/pacerbot-data/paint-01.csv"
    python3 linux/tests/replay_benchmark.py "$R" --video "$V" --model "$M" \
      --geometry --warmup 10 --frames 120 --cool-to 70 \
      --destination "$HOME/pacerbot-data/results/paint-01"

The sweep uses default threshold .5. Compare identical file hashes, frame
range and settings; select by warmed end-to-end processing, not just graph
latency. Report inference separately from visualization/writer overhead.
See [timing definitions](../linux/perception/README.md). Monitor cooling
and stop if repeatedly throttled. Use a forward-facing labeled clip to
evaluate actual geometry; the longer downward video is a timing source.

## RK3566 deployment readiness

Verified Debian packages python3-rknnlite2 and rknpu2-rk356x 2.3.0-1,
librknnrt.so.2.3.0, /usr/include/rknn_api.h, renderD129 pointing to
the RKNPU platform driver. Device enumeration does not prove execution.
The [Toolkit2 repository](https://github.com/airockchip/rknn-toolkit2)
distinguishes conversion versus Lite/runtime. Follow the matching release's
operator list and [Rockchip conversion example](https://github.com/airockchip/rknn_model_zoo/blob/main/examples/yolov5/python/convert.py)
for RK3566. Start with ONNX opset 13; this is a chosen baseline, not a
guarantee of every Resize attribute or grouped Conv on every compiler.

Mac trains and exports. Use a supported x86-64 Linux host with a matching
Toolkit2 wheel, Python version and dependencies (prefer version matched to
2.3.0 runtime); do not assume macOS or install full Toolkit2 on the board.
Copy scripts, ONNX and the reviewed dataset **only to a trusted local
conversion host**. Example with a new directory on that host:

    # Mac
    HOST=user@linux-host
    scp -r ml "$RUN/paint.onnx" "$D" "$HOST:~/paint-conversion/"
    # Linux, matching isolated Toolkit2 environment, from ~/paint-conversion
    python ml/review.py track-v1 calibrate --count 100 --seed 17
    python ml/convert.py paint.onnx float.rknn
    python ml/convert.py paint.onnx int8.rknn --calibration track-v1/calibration.txt
    # After verification, from Linux
    scp int8.rknn radxa@radxa.local:pacerbot-data/paint-01.rknn

Create the destination first. Generate paths on the conversion host.
Calibration samples without replacement from audited training rows; manually
check coverage of real illumination, curves and negatives. No final test
images. No usable calibration set yet. Inspect compile logs and unsupported
operators, fallback, input color order and resize with a known red/blue
probe. Use raw RGB bytes with converter mean zero/std 255, never normalize
twice. Validate float first on identical frames, then measure INT8 drift,
near-threshold flips, thin-line recall and geometry dropout on validation.

Proposed adapter only: optional CMake switch off by default, separate
Detector implementation linking librknnrt only when requested. Query SDK,
driver, memory, tensor dimensions, format, strides, type, scale and zero
point; don't reinterpret NHWC as NCHW. For quantized outputs use requested
float conversion or scale × (q − zero point), never both. Share binary resize
and geometry with ORT. Check memory allocation, output release, synchronization,
warm-up, latency percentiles, CPU, process RSS **and** driver memory/thermal
behavior over sustained replay. No backend claimed until a compiled model
and reference results exist.

## Handoff

1. Recover board space yourself or expand storage; archive originals first.
2. Finalize a rigid, repeatable mount. Check preview while stationary and
   moving: see both near boundaries and enough forward track into a bend;
   avoid pitch that leaves paint only at the upper edge. Record setup ID,
   pitch/height, exposure, site, date, direction, speed and vibration changes.
3. Collect independent sessions on straights and both curve directions,
   multiple lane positions and adjacent lanes. Include sunlight, overcast,
   dusk/floodlights, deep moving shadows, wet glare, worn paint, occlusion,
   blur and no-paint negatives. Current sheets do not establish most of these.
4. Review masks, reserve unseen sessions, run Mac tests, train, check visual
   errors, export and compare. Only then benchmark trained replay and RKNN.

Suggested commits (none made; stage selected paths/hunks, not recordings):

1. Preserve prior replay timing changes in linux/tools/lane_replay.cpp,
   linux/tests/{replay_benchmark.py,replay_smoke.py}, linux/perception/README.md.
2. Dataset: .gitignore, ml/{prepare.py,review.py,ANNOTATION.md,requirements.txt}.
3. Training: ml/{model.py,cost.py,metrics.py,augment.py,config.json,train.py,
   test_phase2.py,requirements-mac.txt}.
4. Deployment: ml/{export.py,convert.py}, linux/tests/paint_fixture.py.
5. Geometry and threshold: linux/perception/{CMakeLists.txt,geometry.h,
   geometry.cpp,lane.h,lane.cpp,README.md}, linux/tests/{geometry.cpp,
   segmentation.py,replay_benchmark.py}, linux/tools/lane_replay.cpp.
6. Report and checklist: ml/{README.md,PROGRESS.md}.
