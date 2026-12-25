#!/usr/bin/env python3
"""Times pose, a set's frames as one batch, and writes the record (design §4.2, §9 stage 0; the plan's Task 5).

    python3 tools/measure_pose.py --machine LABEL (--camera FILE | --size WxH) [--stand-in cpu] [--model DIR]
                                  [--sets N] [--warmup W] [--out DIR] [--build DIR] [--device D]
                                  [--backbone B ...]

**The grid** (the plan's Call 17): each backbone `tools/make_timing_net.py --list` gives, at the camera file's size,
half and a third (the network's input; the frames are always the camera's size), FP16 and FP32, one frame a slot as the batch, 500 sets of
warm-up then 10,000 timed. Each untrained network is made by `make_timing_net.py`, its engine by `xspectator-engine`, and
it is timed by `xspectator-measure pose`. `--model DIR` times that one model folder instead of the grid.
`--backbone B`, which may be given more than once, times only those of the grid, and the record's name ends in them: the
whole grid takes hours, and a machine may be free for less.

**The record**, `OUT/<label>/<date>-pose.md` with its `.json` beside (OUT is `docs/measurements` by default): the
machine's label; the GPU's model, driver, CUDA, TensorRT and clocks as `nvidia-smi` reports them; per row the model and
backbone, the input, the precision, the median, 99%, 99.9% and largest time in ms, and the heap allocations after
start on the thread that ran pose; when it started and ended, and the machine's load then. The machine is named by its label only, never its host name.

**`--stand-in cpu`** times ONNX Runtime on this CPU instead, FP32 only: its record says `GPU: none` and "CPU stand-in:
not a GPU number". Without it, a build without XSPECTATOR_GPU refuses, naming it.

A number from a GPU other than rig 1's is indicative only: the go/no-go is repeated on rig 1's RTX 5070 Ti before
the cameras are ordered (design §9). The TARGET (§4.2: 12 ms median, 20 ms for 99.9%) is printed beside the rows and
not judged here; stage 0 reads the row of the starting model when it is chosen.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

STAND_IN_LINE = "CPU stand-in: not a GPU number"
TARGET = "TARGET (design §4.2): 12 ms median, 20 ms for 99.9%, a set's frames as one batch; not judged here"
INDICATIVE = ("A number from a GPU other than rig 1's RTX 5070 Ti is indicative only: the go/no-go is repeated there "
              "before the cameras are ordered (design §9).")
NONE = "none"
GRID_SETS, GRID_WARMUP = 10_000, 500  # the plan's Call 17
FACTORS = (1, 2, 3)  # the camera file's size, half and a third
LABEL = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


class Refused(Exception):
    pass


def size(text: str) -> tuple[int, int]:
    found = re.fullmatch(r"(\d+)x(\d+)", text)
    if not found or int(found[1]) < 1 or int(found[2]) < 1:
        raise Refused(f"a size must be WxH, not {text!r}")
    return int(found[1]), int(found[2])


def camera_size(args) -> tuple[int, int]:
    if bool(args.camera) == bool(args.size):
        raise Refused("give the camera's size by --camera FILE or --size WxH (one of them)")
    if args.size:
        return size(args.size)
    from wl_xspectator import rig

    camera = rig.load_camera(args.camera)
    return camera.width_px, camera.height_px


def grid(frame: tuple[int, int], stand_in: bool, backbones: list[str]) -> list[dict]:
    """The rows to time: each backbone at each input, each precision. The CPU stand-in runs FP32 only."""
    precisions = ("fp32",) if stand_in else ("fp16", "fp32")
    return [{"backbone": b, "input": (frame[0] // f, frame[1] // f), "precision": p}
            for b in backbones for f in FACTORS for p in precisions]


def nvidia_smi(device: int) -> dict:
    """The GPU as `nvidia-smi` reports it now: model, driver, the driver's CUDA, and the clocks in MHz."""
    fields = ("name", "driver_version", "clocks.sm", "clocks.mem", "clocks.max.sm", "clocks.max.mem", "pstate",
              "pcie.link.gen.current", "pcie.link.width.current", "pcie.link.width.max")
    try:
        out = subprocess.run(["nvidia-smi", f"--id={device}", "--query-gpu=" + ",".join(fields),
                              "--format=csv,noheader,nounits"], check=True, capture_output=True, text=True).stdout
        head = subprocess.run(["nvidia-smi"], check=True, capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise Refused(f"nvidia-smi could not be run: {e}") from e
    values = [v.strip() for v in out.strip().splitlines()[0].split(",")]
    found = re.search(r"CUDA (?:UMD )?Version:\s*([0-9.]+)", head)
    gpu = dict(zip(fields, values))
    return {"gpu": gpu["name"], "driver": gpu["driver_version"], "driver_cuda": found[1] if found else "unknown",
            "clocks_mhz": {k: gpu[k] for k in fields[2:6]}, "pstate": gpu["pstate"],
            "pcie": {k: gpu[k] for k in fields[7:]}}


def now_and_load() -> dict:
    """The clock with its offset from UTC, and the 1, 5 and 15 minute load averages."""
    return {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "load": [round(v, 2) for v in os.getloadavg()]}


def cpu_name() -> str:
    """The processor's model, as the system names it; never the machine's host name."""
    try:
        if platform.system() == "Darwin":
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True,
                                  check=True).stdout.strip()
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    return platform.machine() or "unknown"


def run_tool(build: Path, tool: str, *args: str) -> str:
    done = subprocess.run([str(build / tool), *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise Refused(f"{tool} {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def time_one(build: Path, model: Path, engine: str, precision: str, frame: tuple[int, int], sets: int,
             warmup: int, device: int) -> dict:
    if engine == "tensorrt":
        run_tool(build, "xspectator-engine", "--model", str(model), "--precision", precision, "--device", str(device))
    out = run_tool(build, "xspectator-measure", "pose", "--engine", engine, "--model", str(model), "--precision",
                   precision, "--size", f"{frame[0]}x{frame[1]}", "--sets", str(sets), "--warmup", str(warmup),
                   "--device", str(device))
    return json.loads(out)


def built_with_gpu(build: Path) -> bool:
    return json.loads(run_tool(build, "xspectator-measure", "about"))["built_with_gpu"]


def git_commit() -> str:
    try:
        head = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                               capture_output=True, text=True, check=True).stdout.strip()
        return head + (" with uncommitted changes" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def measure(args) -> tuple[dict, Path]:
    if not LABEL.fullmatch(args.machine):
        raise Refused("--machine must be a label of lowercase letters, digits and '-', at most 40: the machine's "
                      "label, never its host name")
    if args.backbone:
        import make_timing_net

        if args.model:
            raise Refused("--backbone picks from the grid; --model times one folder: give one of them")
        unknown = [b for b in args.backbone if b not in make_timing_net.BACKBONES]
        if unknown:
            raise Refused(f"no backbone {', '.join(unknown)}; the grid has {', '.join(make_timing_net.BACKBONES)}")
    stand_in = args.stand_in == "cpu"
    engine = "cpu" if stand_in else "tensorrt"
    build = Path(args.build)
    frame = camera_size(args)
    sets = args.sets if args.sets is not None else GRID_SETS
    warmup = args.warmup if args.warmup is not None else GRID_WARMUP

    if not stand_in and not built_with_gpu(build):
        raise Refused(f"{build} was built without XSPECTATOR_GPU: there is no TensorRT to time. Build with "
                      "-DXSPECTATOR_GPU=ON on the NVIDIA machine, or time the CPU stand-in with --stand-in cpu")
    machine = ({"gpu": NONE, "driver": NONE, "driver_cuda": NONE, "clocks_mhz": NONE, "pstate": NONE,
                "pcie": NONE}
               if stand_in else nvidia_smi(args.device))
    before = now_and_load()
    rows = []
    with tempfile.TemporaryDirectory(prefix="xspectator-timing-") as scratch:
        if args.model:
            precisions = ("fp32",) if stand_in else ("fp16", "fp32")
            plan = [(Path(args.model), p) for p in precisions]
        else:
            import make_timing_net

            plan = []
            for row in grid(frame, stand_in, args.backbone or list(make_timing_net.BACKBONES)):
                folder = Path(scratch) / f"{row['backbone']}-{row['input'][0]}x{row['input'][1]}"
                if not folder.exists():
                    try:
                        make_timing_net.build(row["backbone"], *row["input"], folder)
                    except ImportError as e:
                        raise Refused(f"the grid's networks need PyTorch and onnx (offline): {e.name} is missing; "
                                      "or time one folder with --model") from e
                plan.append((folder, row["precision"]))
        for folder, precision in plan:
            result = time_one(build, folder, engine, precision, frame, sets, warmup, args.device)
            note = folder / "timing_net.json"
            result["timing_net"] = json.loads(note.read_text()) if note.exists() else None
            rows.append(result)
    if not stand_in:
        after = nvidia_smi(args.device)
        machine["clocks_mhz_after"], machine["pcie"] = after["clocks_mhz"], after["pcie"]  # at rest the link slows

    first_key = next((r["key"] for r in rows if r.get("key")), None) or {}
    record = {
        "machine": args.machine,
        "date": datetime.date.today().isoformat(),
        "stand_in": STAND_IN_LINE if stand_in else None,
        "gpu": machine["gpu"],
        "driver": machine["driver"],
        "cuda": first_key.get("cuda", NONE),
        "driver_cuda": machine["driver_cuda"],
        "tensorrt": first_key.get("tensorrt", NONE),
        "clocks_mhz": machine["clocks_mhz"],
        "clocks_mhz_after": machine.get("clocks_mhz_after", NONE),
        "pstate": machine["pstate"],
        "pcie": machine["pcie"],
        "cpu": cpu_name(),
        "commit": git_commit(),
        "before": before,
        "after": now_and_load(),
        "backbones": args.backbone or "all",
        "frame": list(frame),
        "batch": rows[0]["batch"],
        "sets": sets,
        "warmup": warmup,
        "target": TARGET,
        "indicative": INDICATIVE,
        "rows": [{"model": r["model"], "backbone": r["backbone"], "input": r["input"], "precision": r["precision"],
                  "engine": r["engine"], "batch": r["batch"], "sets": r["sets"], "warmup": r["warmup"],
                  "failed": r["failed"], "keypoints_not_measured": r["keypoints_not_measured"], "median_ms": r["ms"]["median"], "p99_ms": r["ms"]["p99"],
                  "p999_ms": r["ms"]["p999"], "max_ms": r["ms"]["max"],
                  "allocations_after_start": r["allocations_after_start"],
                  "allocations_counted": r["allocations_counted"], "key": r["key"],
                  "untrained": bool(r["timing_net"]), "built_by": (r["timing_net"] or {}).get("built_by")}
                 for r in rows],
    }
    folder = Path(args.out) / args.machine
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder / "-".join([record["date"], "pose", *(b.replace("_", "-") for b in args.backbone or [])])
    stem.with_suffix(".json").write_text(json.dumps(record, indent=2) + "\n")
    stem.with_suffix(".md").write_text(markdown(record))
    return record, stem.with_suffix(".md")


def markdown(r: dict) -> str:
    clocks = r["clocks_mhz"] if r["clocks_mhz"] == NONE else ", ".join(f"{k} {v}" for k, v in r["clocks_mhz"].items())
    after = (r["clocks_mhz_after"] if r["clocks_mhz_after"] == NONE
             else ", ".join(f"{k} {v}" for k, v in r["clocks_mhz_after"].items()))
    lines = [f"# Pose time: {r['machine']}, {r['date']}", ""]
    if r["stand_in"]:
        lines += [f"**{r['stand_in']}.** ONNX Runtime on this machine's CPU, FP32: it tests the tool, not the GPU.",
                  ""]
    lines += [
        "Written by `tools/measure_pose.py` (the plan's Task 5). A set's frames of the camera's size as one batch, timed "
        "from frames in memory to keypoints, by `xspectator-measure pose`.", "",
        f"- Machine: {r['machine']} (a label)",
        f"- GPU: {r['gpu']}",
        f"- Driver: {r['driver']} (its CUDA: {r['driver_cuda']})",
        f"- CUDA: {r['cuda']}",
        f"- TensorRT: {r['tensorrt']}",
        f"- Clocks (nvidia-smi, MHz) before: {clocks}; after: {after}; performance state: {r['pstate']}",
        "- PCIe link after the last row: " + (NONE if r["pcie"] == NONE else
            f"generation {r['pcie']['pcie.link.gen.current']}, {r['pcie']['pcie.link.width.current']} lanes of the "
            f"card's {r['pcie']['pcie.link.width.max']}: the frames and heatmaps cross it"),
        f"- CPU: {r['cpu']}",
        f"- Commit: {r['commit']}",
        *(f"- {which.capitalize()}: {r[which]['at']}, load average over 1, 5 and 15 minutes "
          f"{', '.join(str(v) for v in r[which]['load'])}" for which in ("before", "after")),
        f"- Frames: {r['frame'][0]} x {r['frame'][1]}, batch {r['batch']}; {r['warmup']} sets of warm-up, then "
        f"{r['sets']} timed",
        "", r["target"] + ".", "", r["indicative"], "",
        "| Model | Backbone | Input | Precision | Median ms | 99% ms | 99.9% ms | Max ms | Allocations after start "
        "| Failed | Not measured |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in r["rows"]:
        lines.append(f"| {row['model']} | {row['backbone']} | {row['input'][0]} x {row['input'][1]} | "
                     f"{row['precision']} | {row['median_ms']:.3f} | {row['p99_ms']:.3f} | {row['p999_ms']:.3f} | "
                     f"{row['max_ms']:.3f} | {row['allocations_after_start']} | {row['failed']} | "
                     f"{row['keypoints_not_measured']} |")
    lines += ["", "Allocations after start: `operator new` on the thread that ran pose, over the timed sets "
                  "(C's malloc and CUDA's allocators are not seen); TensorRT's own, inside its library, are counted too "
                  "(the test `RunAllocatesNothingAfterStart` tells them from ours). Times are nearest-rank. "
                  "Not measured: keypoints of the last set without a finite peak; a row with any is timed too fast. "
                  "Untrained networks are for timing only (design §9); `" + "timing_net.json" + "` of each says how it was built.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--machine", required=True, help="the machine's label, never its host name")
    p.add_argument("--stand-in", choices=["cpu"], help="time ONNX Runtime on this CPU: not a GPU number")
    p.add_argument("--camera", help="a camera file: the frames' size")
    p.add_argument("--size", help="the frames' size, WxH, instead of a camera file")
    p.add_argument("--model", help="time this model folder instead of the grid")
    p.add_argument("--backbone", action="append", help="time only this backbone of the grid; may be repeated")
    p.add_argument("--sets", type=int, help=f"timed sets (default {GRID_SETS})")
    p.add_argument("--warmup", type=int, help=f"untimed sets first (default {GRID_WARMUP})")
    p.add_argument("--out", default=str(ROOT / "docs" / "measurements"))
    p.add_argument("--build", default=os.environ.get("XSPECTATOR_BUILD", str(ROOT / "build")))
    p.add_argument("--device", type=int, default=0)
    args = p.parse_args(argv)
    try:
        record, path = measure(args)
    except Refused as e:
        print(f"measure_pose: {e}", file=sys.stderr)
        return 1
    print(f"measure_pose: wrote {path} ({len(record['rows'])} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
