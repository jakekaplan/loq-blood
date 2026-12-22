"""Compare uncached release scans. Verify the reports before timing anything."""

import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUST = ROOT.parent / "loq"
BINARIES = {
    "Rust": Path(os.getenv("LOQ_RUST", RUST / "target/release/loq")).resolve(),
    "Blood": ROOT / "loq",
}


def bench(label, directory, expected_count=None):
    reports = []
    for binary in BINARIES.values():
        report = json.loads(subprocess.check_output(
            [binary, "check", "--no-cache", "--output-format", "json"], cwd=directory,
        ))
        del report["version"]
        reports.append(report)
    count = reports[0]["summary"]["passed"]
    if reports[0] != reports[1] or (expected_count is not None and count != expected_count):
        raise SystemExit(f"{label}: reports differ or files were skipped\n{reports}")

    samples = {name: [] for name in BINARIES}
    for i in range(22):
        order = list(BINARIES.items())
        if i % 2:
            order.reverse()
        for name, binary in order:
            start = time.perf_counter_ns()
            subprocess.run([binary, "check", "--no-cache"], cwd=directory,
                           stdout=subprocess.DEVNULL, check=True)
            if i >= 2:
                samples[name].append((time.perf_counter_ns() - start) / 1e6)
    timings = [f"{name} {statistics.median(times):.2f} ms" for name, times in samples.items()]
    print(f"{label} ({count} passed)    " + "    ".join(timings))


def main():
    print("Median of 20 runs, including process startup, warm OS cache, no loq cache")
    bench("loq checkout", RUST)
    for label, count, size in [("4 KiB", 1024, 4096), ("1 MiB", 32, 1024 * 1024)]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "loq.toml").write_text("default_max_lines = 100000\n")
            data = (b"x" * 63 + b"\n") * (size // 64)
            for i in range(count):
                folder = root / f"src{i % 16}"
                folder.mkdir(exist_ok=True)
                (folder / f"file{i}.txt").write_bytes(data)
            bench(label, root, count)


if __name__ == "__main__":
    main()
