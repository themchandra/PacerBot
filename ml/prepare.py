"""Streaming inventory and incremental sampling. Index only unless --extract."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import cv2 as cv
import numpy as np


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False))
    tmp.replace(path)


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def quality(frame):
    gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
    return dict(brightness=float(gray.mean()), contrast=float(gray.std()),
                blur_score=float(cv.Laplacian(gray, cv.CV_32F).var()),
                under_pct=100*float((gray <= 5).mean()), over_pct=100*float((gray >= 250).mean()),
                histogram=np.histogram(gray, 8, (0, 256))[0].tolist())


def sample(path, relative, args, rows, seen, thumbs):
    with path.open("rb") as stream:
        key = hashlib.file_digest(stream, "sha256").hexdigest()
    info = dict(source_video=relative, recording_id=key, bytes=path.stat().st_size,
                readable=False, decoded=0, sampled=0, exact=0, near=0, candidates=0)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                            "-of", "json", relative], cwd=args.source, capture_output=True)
    if probe.returncode:
        info["error"] = probe.stderr.decode(errors="replace")
        return info
    meta = json.loads(probe.stdout)
    stream = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    if not stream:
        return info
    info.update(metadata=meta, codec=stream["codec_name"], format=meta["format"]["format_name"],
                width=stream["width"], height=stream["height"], duration=meta["format"].get("duration"))
    cap = cv.VideoCapture(str(path))
    fps = cap.get(cv.CAP_PROP_FPS)
    if not cap.isOpened() or not 0 < fps < 1000:
        cap.release()
        return info
    info["fps"] = fps
    count = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
    targets = np.linspace(0, max(0, count-1), 3, dtype=int)
    tiles = []
    stats = []
    known = {r["frame_number"] for r in rows.values() if r["recording_id"] == key}
    step = max(1, int(np.ceil(fps * args.interval)))
    while cap.grab():
        n = info["decoded"]
        info["decoded"] += 1
        if n % step and n not in targets and n not in known:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            info["error"] = f"decode failed at {n}"
            break
        if n in targets:
            tiles.append(cv.resize(frame, (160, 120), interpolation=cv.INTER_AREA))
        if n % step and n not in known:
            continue
        q = quality(frame)
        stats.append(q)
        info["sampled"] += 1
        uid = f"{key[:24]}-{n:08}"
        digest = hashlib.sha256(frame).hexdigest()
        small = cv.resize(frame, (32, 24), interpolation=cv.INTER_AREA).astype(np.float32)
        distance = min((float(np.abs(small-t).mean()) for t in thumbs), default=256)
        if uid in rows and rows[uid]["sha256"] != digest:
            raise ValueError(f"Decode mismatch for {uid}; use original decoder or a fresh dataset")
        if digest in seen and seen[digest] != uid:
            info["exact"] += 1
            continue
        if uid not in rows and distance < args.diversity:
            info["near"] += 1
            continue
        if uid not in rows and len(rows) >= args.limit:
            continue
        seen[digest] = uid
        if uid not in rows or "thumbnail" not in rows[uid]:
            thumbs.append(small)
        info["candidates"] += 1
        row = rows.setdefault(uid, dict(image_id=uid, source_video=relative, recording_id=key,
            image_path=f"images/{uid}.png", annotation_path=f"masks/{uid}.png",
            frame_number=n, timestamp=n/fps, width=frame.shape[1], height=frame.shape[0],
            sha256=digest, duplicate_status="selected", nearest_mae=distance,
            recording_session="unknown", camera_setup_id="unknown", location="unknown",
            visibility="unknown", lighting="unknown", geometry="unknown",
            annotation_status="unreviewed", split="unassigned", **q))
        row.setdefault("thumbnail", small.astype(np.uint8).tobytes().hex())
        dest = args.root / "images" / (uid+".png")
        if args.extract and not args.dry_run and not dest.exists():
            if shutil.disk_usage(args.root).free < 1_074_000_000 + frame.nbytes*2:
                raise RuntimeError("Storage reserve: extract on workstation")
            tmp = dest.with_suffix(".tmp.png")
            if not cv.imwrite(str(tmp), frame):
                raise IOError(tmp)
            tmp.replace(dest)
    cap.release()
    info["readable"] = bool(info["decoded"] and not info.get("error") and
                            (not count or count == info["decoded"]))
    if stats:
        info["means"] = {k: float(np.mean([s[k] for s in stats])) for k in stats[0] if k != "histogram"}
    if tiles:
        tile = cv.hconcat((tiles + [tiles[-1]]*2)[:3])
        cv.putText(tile, path.stem, (3, 15), cv.FONT_HERSHEY_SIMPLEX, .45, (0, 255, 255))
        args.tiles.append(tile)
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--interval", type=float, default=.4)
    p.add_argument("--diversity", type=float, default=4)
    p.add_argument("--limit", type=int, default=400)
    p.add_argument("--extract", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.limit < 1 or a.interval <= 0 or a.diversity < 0:
        p.error("Invalid sampling parameters")
    cv.setNumThreads(1)
    a.tiles = []
    if not a.dry_run:
        (a.root/"images").mkdir(parents=True, exist_ok=True)
    manifest = a.root/"manifest.json"
    rows = load(manifest, {})
    seen = {r["sha256"]: uid for uid, r in rows.items()}
    thumbs = [np.frombuffer(bytes.fromhex(r["thumbnail"]), np.uint8).reshape(24,32,3).astype(np.float32)
              for r in rows.values() if "thumbnail" in r]
    inventory = {r["source_video"]: r for r in load(a.root/"inventory.json", [])}
    for path in sorted(a.source.rglob("*")):
        if path.suffix.lower() not in (".mp4", ".mov", ".avi", ".mkv"):
            continue
        info = sample(path, str(path.relative_to(a.source)), a, rows, seen, thumbs)
        inventory[info["source_video"]] = info
        print(info["source_video"], info["decoded"], info["candidates"], info["near"], info["readable"], flush=True)
        if not a.dry_run:
            save(manifest, rows)
            save(a.root/"inventory.json", list(inventory.values()))
            if a.tiles:
                cv.imwrite(str(a.root/"contact.jpg"), cv.vconcat(a.tiles))
    print(len(rows), "indexed")


if __name__ == "__main__":
    main()
