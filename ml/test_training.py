"""End-to-end checks for frozen training inputs and split integrity."""
import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2 as cv
import numpy as np

from prepare import load, save


@unittest.skipUnless(importlib.util.find_spec("torch"), "Requires PyTorch")
class TrainingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_dir = self.root / "run"
        (self.root / "images").mkdir()
        (self.root / "masks").mkdir()
        self.rows = {}
        for i, uid in enumerate(("train", "val", "test")):
            x = np.full((48, 64, 3), 40 + i, np.uint8)
            y = np.zeros(x.shape[:2], np.uint8)
            y[:, 4:12+i] = 1
            cv.imwrite(str(self.root / f"images/{uid}.png"), x)
            cv.imwrite(str(self.root / f"masks/{uid}.png"), y)
            self.rows[uid] = dict(image_id=uid, image_path=f"images/{uid}.png",
                                  annotation_path=f"masks/{uid}.png", split=uid,
                                  annotation_status="approved", height=48, width=64,
                                  sha256=hashlib.sha256(x).hexdigest())
        c = load(Path(__file__).with_name("config.json"), {})
        c.update(width=32, height=24, channels=4, epochs=1)
        save(self.root / "config.json", c)

    def invoke(self, *args):
        from train import main
        save(self.root / "manifest.json", self.rows)
        argv = ["train", str(self.root), str(self.run_dir), "--device", "cpu",
                "--config", str(self.root / "config.json"), *args]
        with patch.object(sys, "argv", argv):
            main()

    def test_frozen_splits(self):
        self.invoke()
        self.invoke("--resume")
        self.invoke("--evaluate", "val")
        self.rows["train"]["split"], self.rows["test"]["split"] = "test", "train"
        for args in [("--resume",), ("--evaluate", "test")]:
            with self.assertRaisesRegex(ValueError, "dataset"):
                self.invoke(*args)
        self.assertFalse((self.run_dir / "test").exists())

    def test_changed_label(self):
        self.invoke()
        path = self.root / "masks/train.png"
        y = cv.imread(str(path), cv.IMREAD_UNCHANGED)
        y[0, 0] = 1
        cv.imwrite(str(path), y)
        with self.assertRaisesRegex(ValueError, "dataset"):
            self.invoke("--resume")

    def test_resize_loses_paint(self):
        y = np.zeros((48, 64), np.uint8)
        y[:, 1] = 1
        cv.imwrite(str(self.root / "masks/train.png"), y)
        with self.assertRaisesRegex(ValueError, "train.*resiz"):
            self.invoke()
        self.assertFalse(self.run_dir.exists())

    def test_unverified_checkpoint(self):
        import torch
        self.invoke()
        path = self.run_dir / "best.pt"
        state = torch.load(path, map_location="cpu", weights_only=True)
        del state["dataset_digest"]
        torch.save(state, path)
        with self.assertRaisesRegex(ValueError, "dataset"):
            self.invoke("--evaluate", "val")
