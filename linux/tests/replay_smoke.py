"""Run with Python, numpy, opencv-python and onnx. No trained weights needed."""
import csv
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
import onnx
from onnx import TensorProto, helper


def fixture(folder):
    video = folder / "lanes.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    assert writer.isOpened()
    for centers in [(80, 240), (112, 272), (48, 208), (80,), ()]:
        frame = np.zeros((240, 320, 3), np.uint8)
        for x in centers:
            frame[:, x-4:x+5] = 255
        writer.write(frame)
    writer.release()
    model = folder / "mean.onnx"
    graph = helper.make_graph(
        [helper.make_node("ReduceMean", ["rgb"], ["mask"], axes=[1], keepdims=1)],
        "brightness",
        [helper.make_tensor_value_info("rgb", TensorProto.FLOAT, [1, 3, 240, 320])],
        [helper.make_tensor_value_info("mask", TensorProto.FLOAT, [1, 1, 240, 320])],
    )
    onnx.save(helper.make_model(graph, ir_version=8,
                                opset_imports=[helper.make_opsetid("", 13)]), model)
    return video, model


def check(folder, video, name, options):
    metrics, output = folder / (name + ".csv"), folder / (name + ".mp4")
    command = [sys.argv[1], "--video", video, "--metrics", metrics, "--output", output, *options]
    subprocess.run(command, check=True)
    with metrics.open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 5
    cap = cv2.VideoCapture(str(output))
    for index, (row, expected) in enumerate(zip(rows, [0, .2, -.2, None, None])):
        assert cap.read()[0]
        assert int(row["frame"]) == index and float(row["video_ms"]) == index * 100
        assert float(row["processing_ms"]) >= float(row["inference_ms"]) >= 0
        assert all(float(row[key]) >= 0 for key in ("draw_ms", "write_ms", "cpu_ms"))
        assert int(row["valid"]) == (expected is not None)
        if expected is None:
            assert row["offset"] == ""
        else:
            assert abs(float(row["offset"]) - expected) < .02
    assert not cap.read()[0]
    cap.release()
    assert subprocess.run(command, capture_output=True).returncode != 0


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        clip, weights = fixture(root)
        check(root, clip, "onnx", ["--model", weights, "--probabilities"])
        check(root, clip, "classical", ["--classical"])
