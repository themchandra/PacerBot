"""Real C++ replay: asymmetric color thresholds and quarter-scale output."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np
import onnx
from onnx import helper as h, TensorProto as T


def run(root, exe):
    clip = root/"channels.mp4"
    writer = cv.VideoWriter(str(clip),cv.VideoWriter_fourcc(*"mp4v"),10,(320,240))
    assert writer.isOpened()
    for color in [(0,0,255),(255,0,0),(0,255,0),(0,0,70),(0,0,0),(0,0,255)]:
        frame = np.zeros((240,320,3),np.uint8)
        for x in [112,272]:
            frame[:,x-8:x+8] = color
        writer.write(frame)
    writer.write(np.full_like(frame,(0,0,255)))
    writer.release()
    for probs in [False,True]:
        model = root/f"red{probs}.onnx"
        metrics = model.with_suffix(".csv")
        graph = h.make_graph([h.make_node("Conv",["rgb","w","b"],["y"],strides=[2,2])],
            "red", [h.make_tensor_value_info("rgb",T.FLOAT,[1,3,120,160])],
            [h.make_tensor_value_info("y",T.FLOAT,[1,1,60,80])],
            [h.make_tensor("w",T.FLOAT,[1,3,1,1],[1,0,0]),
             h.make_tensor("b",T.FLOAT,[1],[0 if probs else -.5])])
        onnx.save(h.make_model(graph,ir_version=8,opset_imports=[h.make_opsetid("",13)]),model)
        subprocess.run([exe,"--video",clip,"--model",model,"--geometry","--metrics",metrics,
                        *(["--probabilities"] if probs else [])],check=True)
        with metrics.open() as f:
            rows = list(csv.DictReader(f))
        assert [int(r["valid"]) for r in rows] == [1,0,0,0,0,1,0], rows
        assert abs(float(rows[0]["offset"])-.2)<.025
        strict = root/f"strict{probs}.csv"
        subprocess.run([exe,"--video",clip,"--model",model,"--threshold",".2" if probs else ".99","--metrics",strict,
                        *(["--probabilities"] if probs else [])],check=True)
        with strict.open() as f:
            flags = [int(r["valid"]) for r in csv.DictReader(f)]
            assert flags == ([1,0,0,1,0,1,0] if probs else [0]*7)
        assert float(rows[0]["geometry_ms"])>0 and rows[1]["heading_rad"]==""


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        run(Path(d),sys.argv[1])
