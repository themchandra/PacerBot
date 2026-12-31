"""Untrained default PaintNet inference topology with identity BN omitted and no biases.
For plumbing only. Not a trained model or a substitute for Torch export parity.
"""
import sys
from pathlib import Path
import numpy as np
import onnx
from onnx import helper as h, numpy_helper as tensor, TensorProto as T


def fixture():
    rng = np.random.default_rng(17)
    nodes = []
    params = [tensor.from_array(np.float32([1,1,2,2]),name="scales")]

    def op(kind,*inputs,**attrs):
        name = f"x{len(nodes)}"
        nodes.append(h.make_node(kind,inputs,[name],**attrs))
        return name

    def conv(x,i,o,k,stride=1,groups=1,relu=True):
        key = f"w{len(nodes)}"
        w = rng.normal(0,(2/(k*k*i/groups))**.5,(o,i//groups,k,k))
        params.append(tensor.from_array(w.astype(np.float32),name=key))
        z = op("Conv",x,key,group=groups,pads=[k//2]*4,strides=[stride]*2)
        return op("Relu",z) if relu else z

    def block(x,i,o,stride=1):
        return conv(conv(x,i,i,3,stride,i),i,o,1)

    def skip(x,y):
        up = op("Resize",x,"","scales",mode="nearest",
                coordinate_transformation_mode="asymmetric",nearest_mode="floor")
        return op("Concat",up,y,axis=1)

    half = conv("rgb",3,12,3,2)
    quarter = block(half,12,24,2)
    deep = block(block(block(quarter,24,48,2),48,48),48,48)
    mid = block(skip(deep,quarter),72,24)
    fine = block(skip(mid,half),36,12)
    conv(block(skip(fine,"rgb"),15,12),12,1,1,relu=False)
    nodes[-1].output[0] = "logits"
    graph = h.make_graph(nodes,"UNTRAINED-shape-probe",
                         [h.make_tensor_value_info("rgb",T.FLOAT,[1,3,240,320])],
                         [h.make_tensor_value_info("logits",T.FLOAT,[1,1,240,320])],params)
    model = h.make_model(graph,ir_version=8,opset_imports=[h.make_opsetid("",13)])
    onnx.checker.check_model(model,full_check=True)
    return model


if __name__ == "__main__":
    model = fixture()
    with Path(sys.argv[1]).open("xb") as stream:
        stream.write(model.SerializeToString())
