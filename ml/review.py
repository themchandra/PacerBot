"""Lossless annotation import, audit, grouped assignment and calibration lists."""
import argparse
import hashlib
import random
from collections import Counter
from pathlib import Path

import cv2 as cv
import numpy as np

from prepare import load, save


def image(root, row):
    data = cv.imread(str(root / row["image_path"]), cv.IMREAD_UNCHANGED)
    if (data is None or data.shape != (row["height"], row["width"], 3)
            or hashlib.sha256(data).hexdigest() != row["sha256"]):
        raise ValueError(f"Missing or mismatched image {row['image_id']}")
    return data


def mask(path, shape, white=False):
    data = cv.imread(str(path), cv.IMREAD_UNCHANGED)
    if (data is None or data.dtype != np.uint8 or data.shape != shape
            or not np.isin(data, [0, 255] if white else [0, 1, 255]).all()):
        raise ValueError(f"Invalid mask {path}")
    if white:
        return data // 255
    if np.all(data == 255):
        raise ValueError(f"All ignored: {path}")
    return data


def groups(row, keys):
    for k in ["recording_id", "sha256", *keys]:
        value = row.get(k)
        if value not in (None, "", "unknown"):
            yield k, value


def assign(rows, keys, ratios, seed):
    # Merge transitive links (e.g. two clips sharing a session and a third sharing setup).
    components = []
    for row in rows:
        tokens = set(groups(row, keys))
        members = [row]
        for old, items in components.copy():
            if tokens & old:
                components.remove((old, items))
                tokens.update(old)
                members.extend(items)
        components.append((tokens, members))
    slots = [i for i, v in enumerate(ratios) if v > 0]
    if len(components) < len(slots) or not slots or min(ratios) < 0:
        raise ValueError("Need independent groups for requested splits")
    random.Random(seed).shuffle(components)
    counts = [0]*3
    for n, (_, items) in enumerate(components):
        empty = [i for i in slots if not counts[i]]
        options = empty if len(components)-n == len(empty) else slots
        i = max(options, key=lambda j: len(rows)*ratios[j]/sum(ratios)-counts[j])
        counts[i] += len(items)
        for row in items:
            row["split"] = ("train", "val", "test")[i]
    return counts


def audit(root, rows, keys, strict=False):
    owners, hashes, totals = {}, {}, {}
    pixels = {}
    expected = set()
    errors = []
    for uid, row in rows.items():
        split = row["split"]
        path = root/"masks"/(uid+".png")
        expected.add(path)
        for token in groups(row, keys):
            if owners.setdefault(token, split) != split:
                errors.append(f"Leakage {token}")
        try:
            if (row["image_id"] != uid or row["image_path"] != f"images/{uid}.png"
                    or row["annotation_path"] != f"masks/{uid}.png"):
                raise ValueError(f"Bad pairing {uid}")
            if not path.exists():
                errors.append(f"Missing mask {uid}")
            if row["annotation_status"] != "approved" or split not in ("train", "val", "test"):
                errors.append(f"Not approved or assigned {uid}")
            frame = image(root, row)
            if row["sha256"] in pixels:
                errors.append(f"Duplicate image {uid} and {pixels[row['sha256']]}")
            pixels[row["sha256"]] = uid
            if not path.exists():
                continue
            y = mask(path, frame.shape[:2])
            digest = hashlib.sha256(y).hexdigest()
            if digest in hashes:
                print("Repeated mask (check negatives)", hashes[digest], uid)
            hashes[digest] = uid
            totals.setdefault(split, Counter()).update(dict(zip(*np.unique(y, return_counts=True))))
        except ValueError as exc:
            errors.append(str(exc))
    errors.extend(f"Orphan image {p}" for p in (root/"images").glob("*.png") if p.stem not in rows)
    errors.extend(f"Orphan {p}" for p in (root/"masks").glob("*") if p not in expected)
    for split, c in totals.items():
        frac = c[1]/(c[0]+c[1])
        print(split, c, "foreground fraction", frac)
        if not c[1] or not c[0]:
            errors.append("Empty class in "+split)
        elif min(frac, 1-frac) < .005:
            print("Extreme imbalance:", split)
    if strict and errors:
        raise ValueError(str(errors[:5]))
    return errors


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["audit", "preview", "approve", "split", "calibrate", "propose"])
    p.add_argument("--uid")
    p.add_argument("--file", type=Path)
    p.add_argument("--white", action="store_true", help="import 0/255 as 0/1")
    p.add_argument("--keys", nargs="*", default=["recording_session", "group"])
    p.add_argument("--ratios", nargs=3, type=float, default=[.8, .2, 0])
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--count", type=int, default=100)
    a = p.parse_args()
    root = a.root
    manifest = root/"manifest.json"
    rows = load(manifest, {})
    if not rows:
        p.error("Empty manifest")
    if a.action == "audit":
        errors = audit(root, rows, a.keys)
        print(*errors, sep="\n")
        raise SystemExit(bool(errors))
    if a.action == "split":
        if any(r["split"] != "unassigned" for r in rows.values()):
            p.error("Use a fresh manifest version; existing splits locked")
        print(assign(list(rows.values()), a.keys, a.ratios, a.seed))
        save(manifest, rows)
        return
    if a.action == "calibrate":
        audit(root, rows, a.keys, strict=True)
        paths = [str((root/r["image_path"]).resolve()) for r in rows.values() if r["split"] == "train"]
        random.Random(a.seed).shuffle(paths)
        if not paths or a.count < 1:
            p.error("No calibration inputs")
        with (root/"calibration.txt").open("x") as out:
            print(*paths[:a.count], sep="\n", file=out)
        return
    row = rows[a.uid]
    frame = image(root, row)
    if a.action == "propose":
        y = cv.inRange(cv.cvtColor(frame, cv.COLOR_BGR2HSV), (0,0,150), (180,75,255)) // 255
        folder = "proposals"
    else:
        if not a.file or a.file.stem != a.uid or a.file.suffix != ".png":
            p.error("Use a matching image_id.png")
        y = mask(a.file, frame.shape[:2], a.white)
        folder = "masks" if a.action == "approve" else "review"
        if folder == "review":
            overlay = frame.copy()
            overlay[y == 1] = (0,255,0)
            overlay[y == 255] = (255,0,255)
            y = cv.addWeighted(frame, .4, overlay, .6, 0)
            (root/folder).mkdir(exist_ok=True)
            if not cv.imwrite(str(root/folder/a.file.name), y):
                raise IOError(a.file)
            return
    (root/folder).mkdir(exist_ok=True)
    with (root/folder/(a.uid+".png")).open("xb") as out:
        out.write(cv.imencode(".png", y)[1])
    if folder == "masks":
        row["annotation_status"] = "approved"
        save(manifest, rows)


if __name__ == "__main__":
    main()
