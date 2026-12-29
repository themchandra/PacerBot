"""Check a generated replay against every exported frame and source PTS."""
import json
import math
import os
from pathlib import Path
import unittest

from prepare_replay import ROOT, TRACKS, read_frames, timestamps


class ReplayTest(unittest.TestCase):
    def test_alignment(self):
        folder = Path(os.getenv("PACERBOT_REPLAY_DIR", ROOT/"web/build/replays"))
        source = ROOT/"ml/data_collection/captures"
        index = json.loads((folder/"index.json").read_text())
        self.assertTrue(index["clips"])
        self.assertEqual([c["id"] for c in index["clips"]],
                         [key for key in TRACKS if (source/f"video_20261211_{key}.mp4").is_file()])
        for clip in index["clips"]:
            with self.subTest(clip=clip["id"]):
                path = folder/clip["id"]
                data = json.loads((path/"data.json").read_text())
                times = timestamps(source/clip["file"])
                self.assertEqual(clip["count"], len(times))
                self.assertEqual(data["times"], times)
                self.assertEqual(data["series"], read_frames(path, times, index["methods"]))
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
    unittest.main()
