"""Mac pilot: sample track clips, annotate locally, train a frozen subset."""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import cv2 as cv
import numpy as np

from prepare import sample, save, load
from review import audit

HERE = Path(__file__).resolve().parent
DATA = HERE / "local-paint"
sys.path.insert(0, str(HERE.parent / "web"))
from prepare_replay import TRACKS, timestamps


def extract(root):
    source = HERE / "data_collection/captures"
    root.parent.mkdir(exist_ok=True, parents=True)
    if root.exists():
        raise SystemExit(f"Already exists: {root}. Run 'label' to resume.")
    seen, thumbs, rows, inventory = {}, [], {}, []
    cv.setNumThreads(1)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp)
        (stage / "images").mkdir()
        args = SimpleNamespace(source=source, root=stage, tiles=[], extract=True,
                               dry_run=False, limit=1000, diversity=0)
        for key in TRACKS:
            path = source / f"video_20261211_{key}.mp4"
            times = timestamps(path)
            cap = cv.VideoCapture(str(path))
            fps = cap.get(cv.CAP_PROP_FPS)
            cap.release()
            quota = {"165155":16, "165046":10}.get(key,8)
            # Sample a dense pool, then pick a distinct frame per temporal bin.
            args.interval = .5 / fps
            pool = {}
            info = sample(path, path.name, args, pool, seen, [])
            if not info["readable"] or info["decoded"] != len(times):
                raise ValueError(f"Decode or timestamp mismatch: {path}")
            for bin_ids in np.array_split(list(pool), quota):
                if not len(bin_ids):
                    continue
                def distance(uid):
                    thumb = np.frombuffer(bytes.fromhex(pool[uid]["thumbnail"]),np.uint8).astype(float)
                    return min((np.abs(thumb-t).mean() for t in thumbs), default=256)
                uid = str(max(bin_ids, key=distance))
                row = pool.pop(uid)
                row.update(timestamp=times[row["frame_number"]]/1000,
                           split="val" if key=="165046" else "train",
                           capture_day="2026-12-11", validation_scope="within-day, by clip")
                thumbs.append(np.frombuffer(bytes.fromhex(row["thumbnail"]),np.uint8).astype(float))
                rows[uid] = row
            for unused in pool.values():
                (stage/unused["image_path"]).unlink()
            info["selected"] = sum(r["source_video"]==path.name for r in rows.values())
            inventory.append(info)
            print(path.name, info["selected"], "selected", flush=True)
        save(stage/"inventory.json",inventory)
        save(stage/"manifest.json",rows)
        cv.imwrite(str(stage/"contact.jpg"),cv.vconcat(args.tiles))
        stage.rename(root)


def train(root, device=None):
    rows = {k:r for k,r in load(root/"manifest.json",{}).items()
            if r["annotation_status"]=="approved"}
    for split in ("train","val"):
        if not any(r["split"]==split for r in rows.values()):
            raise SystemExit(f"Approve frames with visible paint in {split} first.")
    runs = root/"runs"
    runs.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runs) as tmp:
        stage = Path(tmp)
        for folder in ("images","masks"):
            (stage/folder).mkdir()
        for row in rows.values():
            for field in ("image_path","annotation_path"):
                shutil.copyfile(root/row[field],stage/row[field])
        save(stage/"manifest.json",rows)
        audit(stage,rows,["recording_session","group"],strict=True)
        run = Path(tempfile.mkdtemp(prefix="pilot-",dir=runs))
        data = run/"dataset"
        stage.rename(data)
    out = run/"weights"
    print("Frozen pilot dataset:",data,flush=True)
    def call(script,*args):
        subprocess.run([sys.executable, HERE/script, *args],check=True)
    flags = ["--device",device] if device else []
    call("train.py",data,out,*flags)
    call("train.py",data,out,"--evaluate","val",*flags)
    call("export.py",run/"paint.onnx","--checkpoint",out/"best.pt")
    print("Within-day validation only. Pilot outputs:",run)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["extract","label","train"])
    p.add_argument("--root", type=Path, default=DATA)
    p.add_argument("--port",type=int,default=18549)
    p.add_argument("--device",choices=["cpu","mps"])
    args = p.parse_args()
    if args.action=="extract":
        extract(args.root)
    elif args.action=="label":
        from studio import serve
        serve(args.root,args.port)
    else:
        train(args.root,args.device)
