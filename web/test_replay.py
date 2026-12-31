"""Check a generated replay against every exported frame and source PTS."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from prepare_replay import OUTPUT, SOURCE, image_hashes, read_frames, recordings, timestamps

source = SOURCE
folder = Path(os.getenv("PACERBOT_REPLAY_DIR", OUTPUT))


def check_images(path, count, methods):
    expected = json.loads((path / "images.json").read_text())
    for name, digest in image_hashes(path, count, methods):
        if expected.get(name) != digest:
            raise ValueError(f"Image checksum mismatch: {path / name}")


class ExportTest(unittest.TestCase):
    def test_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = ["a track.MP4", "video_20261211_164910.mp4", "video_20261229_164910.mp4"]
            for name in names + ["other.csv"]:
                (root / name).touch()
            (root / "folder.mp4").mkdir()
            clips = list(recordings(root))
            self.assertEqual([path.name for _, path in clips], names)
            self.assertEqual(clips[1][0], "164910")
            self.assertEqual(len(dict(clips)), len(names))

    def test_substituted_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("0.jpg", "1.jpg", "hsv-0.png", "hsv-1.png"):
                (root / name).write_text(name)
            hashes = dict(image_hashes(root, 2, ["hsv"]))
            (root / "images.json").write_text(json.dumps(hashes))
            for name in ("0.jpg", "hsv-0.png"):
                with self.subTest(name=name):
                    (root / name).write_text(name.replace("0", "1"))
                    with self.assertRaisesRegex(ValueError, name):
                        check_images(root, 2, ["hsv"])
                    (root / name).write_text(name)


class ReplayTest(unittest.TestCase):
    def test_alignment(self):
        index = json.loads((folder/"index.json").read_text())
        self.assertTrue(index["clips"])
        self.assertEqual([(c["id"], c["file"]) for c in index["clips"]],
                         [(key, path.name) for key, path in recordings(source)])
        for clip in index["clips"]:
            with self.subTest(clip=clip["id"]):
                path = folder/clip["id"]
                data = json.loads((path/"data.json").read_text())
                times = timestamps(source/clip["file"])
                self.assertEqual(clip["count"], len(times))
                self.assertEqual(data["times"], times)
                self.assertEqual(data["series"], read_frames(path, times, index["methods"]))
                check_images(path, len(times), index["methods"])
                for method, rows in data["series"].items():
                    for row in rows:
                        self.assertTrue(all(math.isfinite(v) for v in row.values() if v is not None))
                        self.assertTrue(0 <= row["confidence"] <= 1)
                        self.assertTrue(0 <= row["coverage"] <= 1)
                        self.assertEqual(row["inference_ms"] is not None, method == "onnx")
                        for field in ("left", "right", "heading_rad", "y"):
                            self.assertEqual(row[field] is None, row["offset"] is None)
                        if row["offset"] is not None:
                            self.assertLess(row["left"], row["right"])
                            self.assertLessEqual(abs(row["offset"]), 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=source)
    parser.add_argument("--output", type=Path, default=folder)
    args, remaining = parser.parse_known_args()
    source, folder = args.source, args.output
    unittest.main(argv=[__file__, *remaining])
