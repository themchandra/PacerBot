# Phase 2 — offline only
- [x] P0 root/branch, changes, replay contract, resources inspected. Preserve Phase 1 dirty tree. Only 360 MiB free: lightweight work only, no bulk PNG extraction.
- [x] P1 (indexed only; 120 candidates, see report) inventory, sampling, review, split, architecture
- [x] P2 (Torch absent: workstation verification pending) training, evaluation, augmentation, export, synthetic tests
- [x] P3 (RKNN conversion pending host and trained model) geometry, benchmarking, RKNN
- [x] Review, regression and handoff

Local outputs: ~/pacerbot-data/datasets/phase2. 13 readable clips, 1,685 frames.
No labels or trained network. CTest, replay smoke, color contract and 5 Python cases passed; Torch skipped.
Threshold and geometry replay checks passed after final build. Synthetic
shape probe measured 83.30 ms inference over four warmed frames only.
See [report](README.md) for measured results, commands and pending work.
Next: recover disk space, extract on Mac, acquire independent sessions,
review masks, verify Torch/ONNX and then RKNN. No trained results yet.
