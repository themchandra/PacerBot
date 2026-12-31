"""Regression checks for partial recordings and odd-sized exports. Requires ffmpeg."""
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2


def check(folder, replay, debug):
    whole = folder / "whole.mp4"
    partial = folder / "partial.mp4"
    # Keep the full frame index at the front so the cut file is still decodable.
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=320x240:rate=10", "-frames:v", "40",
                    "-c:v", "mpeg4", "-movflags", "+faststart", whole], check=True)
    data = whole.read_bytes()
    partial.write_bytes(data[:len(data) // 2])
    for command in ([replay, "--video", partial, "--classical"],
                    [debug, partial, folder / "partial-debug"]):
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode != 0 and "Incomplete recording:" in result.stderr, result

    subprocess.run([replay, "--video", whole, "--classical", "--limit", "3"], check=True)
    subprocess.run([debug, whole, folder / "complete-debug"], check=True)

    odd = folder / "odd.mov"
    output = folder / "padded.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc=size=321x241:rate=10", "-frames:v", "4",
                    "-c:v", "png", odd], check=True)
    subprocess.run([replay, "--video", odd, "--classical", "--output", output], check=True)
    cap = cv2.VideoCapture(str(output))
    for _ in range(4):
        ok, frame = cap.read()
        assert ok and frame.shape[:2] == (242, 322)
    assert not cap.read()[0]
    cap.release()


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        check(Path(temp), *sys.argv[1:])
