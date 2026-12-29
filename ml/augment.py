"""Paired augmentation; command produces a deterministic original + variants sheet."""
import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np


def augment(x, y, c, rng):
    h, w = y.shape
    def jitter(key):
        return rng.uniform(-c[key], c[key])

    if rng.random() < c["flip_p"]:
        x, y = cv.flip(x, 1), cv.flip(y, 1)
    if rng.random() < c["geometry_p"]:
        mat = cv.getRotationMatrix2D((w/2, h/2), jitter("degrees"), 1.04)
        mat[:, 2] += [w*jitter("shift"), h*jitter("shift")]
        x = cv.warpAffine(x, mat, (w,h), borderMode=cv.BORDER_REPLICATE)
        y = cv.warpAffine(y, mat, (w,h), flags=cv.INTER_NEAREST, borderValue=255)
    z = x.astype(np.float32)
    if rng.random() < c["light_p"]:
        tint = jitter("tint")
        z = (z/255)**(1+jitter("gamma")) * (255*(1+jitter("gain")))
        z *= [1+tint, 1, 1-tint]
    if rng.random() < c["shadow_p"]:
        band = np.zeros((h,w), np.float32)
        a,b = rng.integers(-w//4, w, 2)
        cv.fillConvexPoly(band, np.int32([[a,0],[a+w//3,0],[b+w//3,h],[b,h]]), 1)
        z *= 1-c["darkening"]*cv.GaussianBlur(band,(11,11),3)[:,:,None]
    if rng.random() < c["noise_p"]:
        z += rng.normal(0,c["sigma"],z.shape)
    z = z.clip(0,255).astype(np.uint8)
    if rng.random() < c["blur_p"]:
        k = c["kernel"]
        z = cv.blur(z,(k,1)) if rng.random()<.5 else cv.GaussianBlur(z,(k,k),0)
    if rng.random() < c["jpeg_p"]:
        z = cv.imdecode(cv.imencode(".jpg",z,[cv.IMWRITE_JPEG_QUALITY,c["jpeg_quality"]])[1],1)
    return z,y


if __name__ == "__main__":
    c = json.loads(Path(__file__).with_name("config.json").read_text())
    cap = cv.VideoCapture(sys.argv[1])
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise ValueError("Cannot read video")
    x = cv.resize(frame,(c["width"],c["height"]))
    rng = np.random.default_rng(c["seed"])
    tiles = [x]+[augment(x,np.zeros(x.shape[:2],np.uint8),c,rng)[0] for _ in range(5)]
    with Path(sys.argv[2]).open("xb") as out:
        out.write(cv.imencode(".jpg",cv.vconcat([cv.hconcat(tiles[:3]),cv.hconcat(tiles[3:])]))[1])
