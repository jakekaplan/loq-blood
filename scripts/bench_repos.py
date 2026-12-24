"""Compare Rust and Blood on six repositories at fixed Git revisions."""

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time
from contextlib import contextmanager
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


@contextmanager
def cache_slot(tree, mode, slots):
    # Both CLIs use .loq_cache. Swap files outside the timed region so
    # neither can invalidate the other's entries, even during warmup.
    if not mode.endswith("_cached"):
        yield
        return
    cache = tree / ".loq_cache"
    parked = slots / "original"
    saved = slots / mode
    if cache.exists():
        cache.rename(parked)
    try:
        if saved.exists():
            saved.rename(cache)
        yield
    finally:
        if cache.exists():
            cache.rename(saved)
        if parked.exists():
            parked.rename(cache)


def invoke(tree, binary, mode, paths, report=False):
    env = os.environ.copy()
    env.pop("RAYON_NUM_THREADS", None)
    if mode == "rust_rayon_1":
        env["RAYON_NUM_THREADS"] = "1"
    cmd = [binary, "check"]
    if not mode.endswith("_cached"):
        cmd.append("--no-cache")
    if mode == "blood_4":
        cmd.extend(["--threads", "4"])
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


def measure(tree, variants, runs, paths, slots, edit=None):
    if edit:
        edit.write_bytes(b"line\n" * 500)
    reference = None
    for mode, binary in variants.items():
        with cache_slot(tree, mode, slots):
            check = invoke(tree, binary, mode, paths, report=True)
            if mode.endswith("_cached"):
                cache = tree / ".loq_cache"
                if not cache.is_file():
                    raise SystemExit(f"{mode} did not create a cache in {tree.name}")
                before = cache.stat().st_mtime_ns
                if invoke(tree, binary, mode, paths, report=True) != check:
                    raise SystemExit(f"Cache mismatch for {tree.name} {mode}")
                if cache.stat().st_mtime_ns != before:
                    raise SystemExit(f"Warm run rewrote the cache in {tree.name} {mode}")
        if reference is None:
            reference = check
        if check != reference:
            raise SystemExit(f"JSON or status mismatch for {tree.name} {mode}")
    status, report = reference
    if edit:
        # Prime each cache with a passing file, then check that both CLIs
        # report a new violation when the file crosses the default limit.
        edit.write_bytes(b"line\n" * 501)
        expected = None
        for mode, binary in variants.items():
            with cache_slot(tree, mode, slots):
                code, updated = invoke(tree, binary, mode, paths, report=True)
            if (code != 1 or (expected and updated != expected)
                    or updated["summary"]["violations"] != report["summary"]["violations"] + 1
                    or not any(v["path"] == edit.name and v["lines"] == 501
                               for v in updated["violations"])):
                raise SystemExit(f"Edit mismatch for {tree.name} {mode}")
            expected = updated
        status, report = 1, expected
    summary = report["summary"]
    if (not summary["files_checked"] or summary["walk_errors"]
            or status != bool(summary["violations"])
            or (paths and summary["files_checked"] != len(paths))):
        raise SystemExit(f"Unexpected report for {tree.name}: {summary}")

    samples = {key: [] for key in variants}
    order = list(variants)
    for i in range(-2, runs):
        if edit:
            # Alternate sizes outside the timed region. Both processes see
            # identical contents and timestamps within a round.
            edit.write_bytes(b"line\n" * (502 + i % 2))
        # Rotate the first CLI each round and reverse the next cycle.
        shift = i % len(order)
        cycle = order[shift:] + order[:shift]
        if (i // len(order)) % 2:
            cycle.reverse()
        for mode in cycle:
            with cache_slot(tree, mode, slots):
                code, elapsed = invoke(tree, variants[mode], mode, paths)
            if code != status:
                raise SystemExit(f"Exit status changed for {tree.name} {mode}")
            if i >= 0:
                samples[mode].append(round(elapsed, 3))
    return {"summary": summary, "ms": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch any missing repositories")
    parser.add_argument("--runs", type=int, default=10,
                        help="Timed runs per variant after two warmups (default %(default)s)")
    parser.add_argument("--parallel", type=Path, help="Include the experimental parallel Blood binary")
    parser.add_argument("--parity", action="store_true",
                        help="Compare both CLIs with and without warm caches, "
                             "plus uncached Blood with four workers")
    parser.add_argument("--one-edit", action="store_true",
                        help="Compare warm caches with one file changed on each run")
    parser.add_argument("--rust-controls", action="store_true",
                        help="Also time Rust with one Rayon thread and Rust with a warm cache")
    parser.add_argument("--readme-only", action="store_true",
                        help="Check only the top-level README in each repository")
    parser.add_argument("--output", type=Path,
                        help="Write raw timings and file counts to this JSON file")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("runs must be positive")
    rust = Path(os.getenv("LOQ_RUST", ROOT.parent / "loq/target/release/loq")).resolve()
    variants = {"rust": rust, "blood": ROOT / "blooq"}
    if args.parity:
        variants.update(blood_4=variants["blood"], rust_cached=rust, blood_cached=variants["blood"])
    if args.parallel:
        variants["blood_parallel"] = args.parallel.resolve()
    if args.rust_controls:
        variants.update(rust_rayon_1=rust, rust_cached=rust)
    if args.one_edit:
        if args.parallel or args.parity or args.rust_controls or args.readme_only:
            parser.error("--one-edit is a standalone comparison")
        variants = {"rust_cached": rust, "blood_cached": ROOT / "blooq"}
    for binary in variants.values():
        if not binary.is_file():
            parser.error(f"Build {binary} first.")
    trees = {name: checkout(name, sha, args.fetch) for name, sha in REPOS.items()}
    default_file = "readme-timings.json" if args.readme_only else "timings.json"
    if args.parity:
        default_file = "parity.json"
    if args.one_edit:
        default_file = "one-edit.json"
    output = args.output or WORK / default_file
    results = {}
    print(f"Median wall time in ms, {args.runs} trials after two warmups", flush=True)
    for project, tree in trees.items():
        paths = ["README.rst" if project == "python/cpython" else "README.md"] if args.readme_only else []
        with tempfile.TemporaryDirectory(dir=WORK) as slots:
            if args.one_edit:
                with tempfile.NamedTemporaryFile(dir=tree, prefix="loq-edit-", suffix=".txt") as source:
                    row = measure(tree, variants, args.runs, paths, Path(slots), Path(source.name))
            else:
                row = measure(tree, variants, args.runs, paths, Path(slots))
        results[project] = {"revision": REPOS[project], **row}
        if paths:
            results[project]["paths"] = paths
        output.write_text(json.dumps(results, indent=2) + "\n")
        medians = {name: statistics.median(values) for name, values in row["ms"].items()}
        times = [f"{name} {ms:.2f}" for name, ms in medians.items()]
        if not args.one_edit:
            times.append(f"Rust/Blood {medians['rust'] / medians['blood']:.2f}x")
        if args.parity or args.one_edit:
            times.append(f"cached Rust/Blood {medians['rust_cached'] / medians['blood_cached']:.2f}x")
        if args.parallel:
            times.append(f"serial/parallel {medians['blood'] / medians['blood_parallel']:.2f}x")
        print(project, row["summary"]["files_checked"], *times, flush=True)


if __name__ == "__main__":
    main()
