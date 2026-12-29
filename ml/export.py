"""Inspect an existing ONNX file or export and verify an approved checkpoint."""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
import onnx


def inspect(path):
    model = onnx.load(path)
    onnx.checker.check_model(model)
    g = model.graph
    print(path, path.stat().st_size, "bytes", sum(int(np.prod(t.dims)) for t in g.initializer),
          "initializer elements", Counter(n.op_type for n in g.node))
    for t in [*g.input,*g.output]:
        print(t.name, onnx.helper.printable_type(t.type))
    return g


def export(a):
    import torch
    import onnxruntime as ort
    from model import create

    state = torch.load(a.checkpoint,map_location="cpu",weights_only=True)
    c = state["config"]
    net = create(c)
    net.load_state_dict(state["model"])
    net.eval()
    x = torch.rand(1,3,c["height"],c["width"])
    with torch.no_grad():
        expected = net(x).numpy()
        with a.path.open("xb") as f:
            torch.onnx.export(net,x,f,input_names=["rgb"],output_names=["logits"],
                              opset_version=a.opset,dynamo=False)
    inspect(a.path)
    session = ort.InferenceSession(str(a.path),providers=["CPUExecutionProvider"])
    actual = session.run(["logits"],{"rgb":x.numpy()})[0]
    np.testing.assert_allclose(actual,expected,rtol=1e-4,atol=1e-5,equal_nan=False)
    print("max absolute difference",np.max(np.abs(actual-expected)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path)
    p.add_argument("--checkpoint",type=Path)
    p.add_argument("--opset",type=int,default=13)
    args = p.parse_args()
    export(args) if args.checkpoint else inspect(args.path)
