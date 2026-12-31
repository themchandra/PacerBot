"""Small depthwise encoder with two spatial skips; RGB -> raw logits."""
import torch
from torch import nn


def block(i, o, stride=1):
    return nn.Sequential(nn.Conv2d(i,i,3,stride,1,groups=i,bias=False),
                         nn.BatchNorm2d(i), nn.ReLU(),
                         nn.Conv2d(i,o,1,bias=False), nn.BatchNorm2d(o), nn.ReLU())


class PaintNet(nn.Module):
    def __init__(self, channels=12):
        super().__init__()
        k = channels
        self.stem = nn.Sequential(nn.Conv2d(3,k,3,2,1,bias=False), nn.BatchNorm2d(k), nn.ReLU())
        self.down = block(k,2*k,2)
        self.context = nn.Sequential(block(2*k,4*k,2), block(4*k,4*k), block(4*k,4*k))
        self.up = nn.Upsample(scale_factor=2, mode="nearest")
        self.quarter = block(6*k,2*k)
        self.half_res = block(3*k,k)
        self.head = nn.Sequential(block(k+3,k), nn.Conv2d(k,1,1))

    def forward(self, x):
        half = self.stem(x)
        quarter = self.down(half)
        deep = self.context(quarter)
        mid = self.quarter(torch.cat([self.up(deep),quarter],1))
        fine = self.half_res(torch.cat([self.up(mid),half],1))
        return self.head(torch.cat([self.up(fine),x],1))


def create(c):
    if any(c[k] <= 0 or c[k] % 8 for k in ("width","height")):
        raise ValueError("Use positive multiples of eight")
    torch.manual_seed(c["seed"])
    model = PaintNet(c["channels"]).eval()
    print("parameters", sum(p.numel() for p in model.parameters()))
    with torch.no_grad():
        if model(torch.zeros(1,3,c["height"],c["width"])).shape != (1,1,c["height"],c["width"]):
            raise ValueError("Output contract mismatch")
    return model
