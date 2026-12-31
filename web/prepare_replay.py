"""Generate an immutable browser replay from a folder of MP4 recordings."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "ml/data_collection/captures"
OUTPUT = ROOT / "web/build/replays"
# Preserve the original clip IDs used by the training pilot.
TRACKS = ("164910", "164951", "165027", "165046", "165155")


def recordings(source):
    legacy = {f"video_20261211_{key}.mp4": key for key in TRACKS}
    for path in sorted(source.iterdir()):
        if path.suffix.lower() == ".mp4" and path.is_file():
            # Keep arbitrary filenames out of URLs and output paths.
            key = legacy.get(path.name) or "clip-" + hashlib.sha256(path.name.encode()).hexdigest()[:16]
            yield key, path


def image_hashes(folder, count, methods):
    for idx in range(count):
        names = [f"{idx}.jpg", *(f"{name}-{idx}.png" for name in methods)]
        for name in names:
            yield name, hashlib.sha256((folder / name).read_bytes()).hexdigest()


def timestamps(source):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
        "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", source,
    ])
    times = [float(f["best_effort_timestamp_time"]) for f in json.loads(raw)["frames"]]
    if not times or any(t <= prev for prev, t in zip(times, times[1:])):
        raise ValueError(f"Missing or non-monotonic timestamps in {source}")
    return [round((t-times[0])*1000, 2) for t in times]


def read_frames(folder, times, methods):
    series = {name: [] for name in methods}
    with (folder / "frames.csv").open() as stream:
        for row in csv.DictReader(stream):
            name = row.pop("method")
            idx = int(row.pop("frame"))
            if idx != len(series[name]) or not (folder/f"{idx}.jpg").is_file() or not (
                folder/f"{name}-{idx}.png"
            ).is_file():
                raise ValueError(f"Missing or mismatched frame {idx} in {folder}")
            series[name].append({key: float(value) if value else None for key, value in row.items()})
    if any(len(values) != len(times) for values in series.values()):
        raise ValueError(f"Decoded frame counts differ in {folder}")
    return series


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT/"linux/build/replay/lane_debug")
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--model", type=Path, help="Optional trained binary-logit ONNX model")
    args = parser.parse_args()
    out = args.output.absolute()
    if out.exists():
        parser.error("Choose a new output directory to preserve existing replays")
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out.parent).free < 1024**3:
        parser.error("Less than 1 GiB available")
    methods = {"contrast": "Local contrast", "hsv": "HSV baseline"}
    if args.model:
        methods["onnx"] = args.model.name
    clips = []
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/"replays"
        stage.mkdir()
        for key, source in recordings(args.source):
            times = timestamps(source)
            folder = stage/key
            command = [args.binary, source, folder]
            if args.model:
                command.append(args.model)
            subprocess.run(command, check=True)
            frames = read_frames(folder, times, methods)
            (folder/"data.json").write_text(json.dumps(
                {"times": times, "series": frames}, allow_nan=False, separators=(",", ":")))
            hashes = dict(image_hashes(folder, len(times), methods))
            (folder/"images.json").write_text(json.dumps(hashes))
            clips.append({"id": key, "file": source.name, "count": len(times)})
        if not clips:
            parser.error(f"No MP4 recordings in {args.source}")
        index = {"clips": clips, "methods": methods, "host": platform.node(),
                 "architecture": platform.machine()}
        (stage/"index.json").write_text(json.dumps(index))
        stage.rename(out)
    print("Published", len(clips), "clips to", out)


if __name__ == "__main__":
    main()
