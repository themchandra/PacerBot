"""Run only on a compatible Linux Toolkit2 host."""
import argparse
from pathlib import Path
from rknn.api import RKNN
from export import inspect


def check(code):
    if code != 0:
        raise RuntimeError(f"RKNN error {code}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--calibration",type=Path)
    a = p.parse_args()
    if a.output.exists() or a.output.is_symlink():
        p.error("New output required")
    graph = inspect(a.model)
    rgb, = graph.input
    logits, = graph.output
    def dims(t):
        return [d.dim_value for d in t.type.tensor_type.shape.dim]
    n,c,h,w = dims(rgb)
    if ((n,c)!=(1,3) or min(h,w)<=0 or dims(logits)!=[1,1,h,w] or
            (rgb.name,logits.name)!=("rgb","logits") or
            any(t.type.tensor_type.elem_type != 1 for t in (rgb,logits))):
        p.error("Expected static FP32 PaintNet")
    converter = RKNN(verbose=True)
    try:
        check(converter.config(target_platform="rk3566",mean_values=[[0,0,0]],std_values=[[255,255,255]]))
        check(converter.load_onnx(model=str(a.model)))
        check(converter.build(do_quantization=a.calibration is not None,
                              dataset=str(a.calibration) if a.calibration else None))
        check(converter.export_rknn(str(a.output)))
    finally:
        converter.release()


if __name__ == "__main__":
    main()
