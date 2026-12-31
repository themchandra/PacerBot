"""Analytical convolution budget for default PaintNet; no Torch required."""
params = macs = 0
for stage, i, o, stride, h in [
    ("stem",3,12,2,120), ("down",12,24,2,60), ("context",24,48,2,30),
    ("deep1",48,48,1,30), ("deep2",48,48,1,30), ("quarter",72,24,1,60),
    ("half",36,12,1,120), ("fine",15,12,1,240), ("head",12,1,1,240)
]:
    if stage == "stem":
        weights, extra = 9*i*o, 2*o
    elif stage == "head":
        weights, extra = i*o, o
    else:
        weights, extra = i*(9+o), 2*(i+o)
    pixels = h*(4*h//3)
    params += weights+extra
    macs += weights*pixels
    print(stage, "input KiB", pixels*stride**2*i/256, "output KiB", pixels*o/256,
          "MAC", weights*pixels)
print(params,"trainable scalars",macs,"conv MAC",params*4,"FP32 bytes")
