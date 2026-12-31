# Mac track paint pilot

Run from the PacerBot root. The current Mac already has the environment and
50 frames. Start or resume the editor with

    ml/.venv/bin/python ml/pilot.py label

Open [Paint studio](http://127.0.0.1:18549/) in one browser tab. Keep the
process running while editing. Ctrl-C stops the local server. No SSH,
network service, controller or camera is required.

## Label a frame

1. Use the top menu to move across clips. The first 24 images and 35–50
   are training images. Images 25–34 are from the validation clip 165046.
2. Follow [the paint protocol](ANNOTATION.md). Zoom in and trace the full
   width of all visible lengthwise paint in green. Use narrower strokes near
   the horizon. Drag or click once then Shift-click successive points.
   Start each separate segment with a normal click. Mark ambiguous pixels
   with Ignore. Use Erase to return to background.
3. Compare with Hide mask. Brush strokes save locally after pointer release.
   Wait for Draft saved before closing. Visibility, lighting and geometry
   are optional and saved on approval. Use Next unfinished to defer a frame.
4. Approve only after inspection. Confirm no paint is for a reviewed
   negative. If you cannot tell, skip it. Approved masks are locked.
   To correct one, copy the dataset to a new version first and follow
   the review protocol. Never edit the raw videos.

Back up ml/local-paint to keep labels. This directory is excluded from Git.
It contains the manifest, original sampled PNGs, drafts, approved grayscale
masks (0 background, 1 paint, 255 ignore) and separate training runs.
Use the editor as the only writer. Do not mix CLI review edits into an open session.

## Train on approved examples

    ml/.venv/bin/python ml/pilot.py train

Choose a mix of clips, including paint examples in both splits. The command
freezes only approved pairs in a fresh runs/pilot-*/dataset, audits the split
and requires both classes in each split. It uses the existing 320×240
PaintNet (11,986 parameters), paired augmentations, weighted BCE + Dice,
early stopping and the Apple GPU when available. Pass --device cpu for CPU.
See config.json for hyperparameters. The selection metric is validation IoU.

The printed run directory contains weights/history.json, best.pt and last.pt
under weights, validation previews and results in weights/val, and the
verified paint.onnx at run level. To build a new offline dashboard replay
set RUN to the printed run directory and run

    ml/.venv/bin/python web/prepare_replay.py --model "$RUN/paint.onnx" --output "$RUN/replays"

See [web instructions](../web/README.md) for serving a separate replay.
The validation clip shares conditions with training. Reserve independent
sessions for later testing before drawing conclusions about robustness.

## Fresh Mac setup only

Requires Python 3.11, ffprobe and the five Dec 11 track MP4s named in
web/prepare_replay.py under ml/data_collection/captures.

    python3.11 -m venv ml/.venv
    ml/.venv/bin/python -m pip install -r ml/requirements-mac.txt
    ml/.venv/bin/python ml/pilot.py extract
    ml/.venv/bin/python ml/test_phase2.py
    ml/.venv/bin/python ml/test_studio.py

Extraction selects diverse frames in temporal bins with source timestamps.
It refuses an existing dataset. To manage a separate version pass
--root /path/to/new/dataset to extract, label and train.
