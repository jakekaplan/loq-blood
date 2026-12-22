"""Compare release CLIs on pinned Git trees. See benchmarks/README.md."""

import argparse
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".blood"
REPOS = {
    "pallets/flask": "49943b5a94413a530761350f04e896f76e8d620e",
    "facebook/react": "0572957be4b113c763d7345f58ccfa79de80bc0e",
    "astral-sh/ruff": "3c69e56f0b85d43579a2737c0bf00c62d9f86a3d",
    "PrefectHQ/prefect": "ce92d65ccc3f6abea0b0893897134230913ddc20",
    "python/cpython": "083a1bfcfcf24b1467fcf45fa477f6d833af2656",
    "apache/airflow": "575c0792779c532de9dd7a968b52466b4335327c",
}


def checkout(project, revision, fetch):
    tree = WORK / "bench-repos" / project.split("/")[1]
    if not tree.exists() and fetch:
        tree.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=tree, check=True)
        subprocess.run(["git", "fetch", "-q", "--depth=1",
                        f"https://github.com/{project}.git", revision], cwd=tree, check=True)
        subprocess.run(["git", "checkout", "-q", "--detach", revision], cwd=tree, check=True)
    if not (tree / ".git").is_dir():
        raise SystemExit(f"Missing {project}. Use --fetch to download the pinned checkouts.")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=tree,
                                    text=True).splitlines()
    if head != revision or any(line != "?? .loq_cache" for line in dirty):
        raise SystemExit(f"Expected clean {project} at {revision} in {tree}")
    if (tree / ".loq_cache").is_symlink() or any(
        (parent / "loq.toml").exists() for parent in (tree, *tree.parents)
    ):
        raise SystemExit(f"Expected an isolated tree without a loq.toml above {tree}")
    return tree


def invoke(tree, binary, mode, paths, report=False):
    env = os.environ.copy()
    env.pop("RAYON_NUM_THREADS", None)
    if mode == "rust_rayon_1":
        env["RAYON_NUM_THREADS"] = "1"
    cmd = [binary, "check"]
    if mode != "rust_cached":
        cmd.append("--no-cache")
    if report:
        cmd.extend(["--output-format", "json"])
    cmd.extend(paths)
    start = time.perf_counter_ns()
    proc = subprocess.run(cmd, cwd=tree, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if report else subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=120)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if proc.returncode not in (0, 1) or proc.stderr:
        raise SystemExit(f"{tree.name} {mode} status {proc.returncode}: {proc.stderr[:400]!r}")
    if report:
        output = json.loads(proc.stdout)
        del output["version"]
        return proc.returncode, output
    return proc.returncode, elapsed


def measure(tree, variants, runs, paths):
    reference = None
    for mode, binary in variants.items():
        check = invoke(tree, binary, mode, paths, report=True)
        if reference is None:
            reference = check
        if check != reference:
            raise SystemExit(f"JSON or status mismatch for {tree.name} {mode}")
    status, report = reference
    summary = report["summary"]
    if (not summary["files_checked"] or summary["walk_errors"]
            or status != bool(summary["violations"])
            or (paths and summary["files_checked"] != len(paths))):
        raise SystemExit(f"Unexpected report for {tree.name}: {summary}")
    if "rust_cached" in variants and not (tree / ".loq_cache").is_file():
        raise SystemExit(f"Rust did not populate the cache in {tree.name}")

    samples = {key: [] for key in variants}
    order = list(variants)
    for i in range(-2, runs):
        # Rotate the first CLI each round and reverse the next cycle.
        shift = i % len(order)
        cycle = order[shift:] + order[:shift]
        if (i // len(order)) % 2:
            cycle.reverse()
        for mode in cycle:
            code, elapsed = invoke(tree, variants[mode], mode, paths)
            if code != status:
                raise SystemExit(f"Exit status changed for {tree.name} {mode}")
            if i >= 0:
                samples[mode].append(round(elapsed, 3))
    return {"summary": summary, "ms": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing repositories")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--parallel", type=Path, help="Include experimental parallel Blood binary")
    parser.add_argument("--rust-controls", action="store_true",
                        help="Include Rayon with one worker and warmed Rust disk cache")
    parser.add_argument("--readme-only", action="store_true",
                        help="Time one explicit file per repo instead of walking the tree")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("runs must be positive")
    rust = Path(os.getenv("LOQ_RUST", ROOT.parent / "loq/target/release/loq")).resolve()
    variants = {"rust": rust, "blood": ROOT / "loq"}
    if args.parallel:
        variants["blood_parallel"] = args.parallel.resolve()
    if args.rust_controls:
        variants.update(rust_rayon_1=rust, rust_cached=rust)
    for binary in variants.values():
        if not binary.is_file():
            parser.error(f"Build {binary} first.")
    trees = {name: checkout(name, sha, args.fetch) for name, sha in REPOS.items()}
    output = args.output or WORK / ("readme-timings.json" if args.readme_only else "timings.json")
    results = {}
    print(f"Median wall time in ms, {args.runs} trials after two warmups", flush=True)
    for project, tree in trees.items():
        paths = ["README.rst" if project == "python/cpython" else "README.md"] if args.readme_only else []
        row = measure(tree, variants, args.runs, paths)
        results[project] = {"revision": REPOS[project], **row}
        if paths:
            results[project]["paths"] = paths
        output.write_text(json.dumps(results, indent=2) + "\n")
        medians = {name: statistics.median(values) for name, values in row["ms"].items()}
        times = [f"{name} {ms:.2f}" for name, ms in medians.items()]
        times.append(f"Rust/Blood {medians['rust'] / medians['blood']:.2f}x")
        if args.parallel:
            times.append(f"serial/parallel {medians['blood'] / medians['blood_parallel']:.2f}x")
        print(project, row["summary"]["files_checked"], *times, flush=True)


if __name__ == "__main__":
    main()
