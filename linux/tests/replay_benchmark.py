"""Headless Linux thread sweep for lane_replay; run each pass in a fresh process."""
import argparse
import csv
import hashlib
import math
import os
from pathlib import Path
import statistics
import time


def monitor(command, log, cool_to):
    thermal = Path("/sys/class/thermal")
    policy = Path("/sys/devices/system/cpu/cpufreq/policy0")

    def find(pattern, kind):
        return next((p for p in thermal.glob(pattern)
                     if (p / "type").read_text().strip() == kind), None)

    zone = find("thermal_zone*", "soc-thermal")
    cooler = find("cooling_device*", "cpufreq-cpu0")

    def read(folder, name, scale=1):
        if folder and (folder / name).is_file():
            return int((folder / name).read_text()) / scale
        return None

    if cool_to is not None:
        if not zone:
            raise RuntimeError("No soc-thermal sensor available for cooldown")
        print(f"{log.stem}: cooling to {cool_to:g} °C (up to 120 s)", flush=True)
        deadline = time.monotonic() + 120
        while read(zone, "temp", 1000) > cool_to or read(cooler, "cur_state"):
            if time.monotonic() >= deadline:
                print("Cooldown timed out; check start_C before comparing runs", flush=True)
                break
            time.sleep(2)

    samples = []
    with log.open("x") as stream:
        writer = csv.writer(stream)
        writer.writerow(["seconds", "soc_C", "MHz", "max_MHz", "cooling_state",
                         "available_MiB", "swap_used_MiB"])
        start = time.monotonic()
        next_update = 0
        pid = os.posix_spawn(str(command[0]), list(map(str, command)), os.environ)
        try:
            while True:
                memory = {line.split(":")[0]: int(line.split()[1]) / 1024
                          for line in Path("/proc/meminfo").read_text().splitlines()
                          if line.startswith(("MemAvailable:", "SwapTotal:", "SwapFree:"))}
                sample = (time.monotonic() - start, read(zone, "temp", 1000),
                          read(policy, "scaling_cur_freq", 1000),
                          read(policy, "scaling_max_freq", 1000), read(cooler, "cur_state"),
                          memory["MemAvailable"], memory["SwapTotal"] - memory["SwapFree"])
                samples.append(sample)
                writer.writerow(sample)
                if sample[0] >= next_update:
                    stream.flush()
                    print(f"{log.stem}: {sample[0]:.0f}s, SoC {sample[1]} °C, "
                          f"cap {sample[3]} MHz, available {sample[5]:.0f} MiB, "
                          f"swap used {sample[6]:.0f} MiB", flush=True)
                    next_update += 60
                done, status, usage = os.wait4(pid, os.WNOHANG)
                if done:
                    break
                time.sleep(.25)
        except BaseException:
            os.kill(pid, 15)
            os.waitpid(pid, 0)
            raise
    if status:
        raise RuntimeError(f"lane_replay exited with {os.waitstatus_to_exitcode(status)}")
    _, temps, frequencies, limits, states, available, swap = zip(*samples)
    return dict(peak_MiB=usage.ru_maxrss / 1024, start_C=temps[0],
                peak_C=max(temps) if zone else None, end_C=temps[-1],
                min_MHz=min(frequencies) if frequencies[0] is not None else None,
                min_cap_MHz=min(limits) if limits[0] is not None else None,
                max_cooling=max(states) if cooler else None,
                min_available_MiB=min(available), start_swap_MiB=swap[0],
                peak_swap_MiB=max(swap), end_swap_MiB=swap[-1])


def run(args, threads, export=False):
    prefix = args.destination / (f"export-{threads}" if export else f"cpu-{threads}")
    metrics = prefix.with_suffix(".csv")
    total = args.warmup + args.frames
    command = [args.executable, "--video", args.video, "--model", args.model,
               "--threads", threads, "--limit", total, "--metrics", metrics]
    if getattr(args, "geometry", False):
        command.append("--geometry")
    if args.probabilities:
        command.append("--probabilities")
    if export:
        command.extend(["--output", prefix.with_suffix(".mp4")])
    telemetry = monitor(command, prefix.with_suffix(".thermal.csv"), args.cool_to)
    with metrics.open() as stream:
        rows = list(csv.DictReader(stream))
    if [int(r["frame"]) for r in rows] != list(range(total)):
        raise ValueError(f"Expected {total} consecutive frames; got {len(rows)}")
    rows = rows[args.warmup:]

    def mean(key):
        return statistics.mean(float(r[key]) for r in rows)

    latency = sorted(float(r["inference_ms"]) for r in rows)
    percentiles = {f"p{p}_ms": latency[math.ceil(len(rows) * p / 100) - 1]
                   for p in (50, 95, 99)}
    processing = mean("processing_ms")
    draw, write = mean("draw_ms"), mean("write_ms")
    frame = processing + draw + write
    return dict(model=args.model.name, backend="ORT-CPU", video=args.video.name,
                geometry=getattr(args, "geometry", False), probabilities=args.probabilities,
                geometry_ms=mean("geometry_ms") if "geometry_ms" in rows[0] else None,
                input_shape=getattr(args, "input_shape", "unknown"), threads=threads, export=export, warmup=args.warmup, frames=len(rows),
                processing_fps=1000 / processing, inference_fps=1000 / mean("inference_ms"),
                inference_ms=mean("inference_ms"), **percentiles, decode_ms=mean("decode_ms"),
                preprocess_ms=mean("preprocess_ms"), postprocess_ms=mean("postprocess_ms"),
                draw_ms=draw, write_ms=write, pipeline_fps=1000 / frame,
                cpu_pct=100 * mean("cpu_ms") / frame, **telemetry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--cool-to", type=float, help="wait up to 120 s before each pass for SoC °C")
    parser.add_argument("--probabilities", action="store_true")
    parser.add_argument("--geometry", action="store_true")
    args = parser.parse_args()
    try:
        import onnx
        tensor = onnx.load(args.model, load_external_data=False).graph.input[0]
        args.input_shape = "x".join(str(d.dim_value) for d in tensor.type.tensor_type.shape.dim)
    except ImportError:
        print("Install Python onnx to record input_shape")
    if args.warmup < 0 or args.frames <= 0:
        parser.error("Require warmup >= 0 and frames > 0")
    args.destination.mkdir(parents=True, exist_ok=False)
    with (args.destination / "inputs.sha256").open("x") as manifest:
        for path in (args.executable, args.video, args.model):
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            print(digest, path.resolve(), sep="  ", file=manifest)
    results = []
    with (args.destination / "summary.csv").open("x") as stream:
        for threads in (1, 2, 3, 4, None):
            if threads is None:
                best = max(results, key=lambda row: row["processing_fps"])
                result = run(args, best["threads"], export=True)
            else:
                result = run(args, threads)
            if not results:
                writer = csv.DictWriter(stream, fieldnames=result.keys())
                writer.writeheader()
            results.append(result)
            writer.writerow(result)
            stream.flush()
            print(result, flush=True)


if __name__ == "__main__":
    main()
