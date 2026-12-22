# How much time does concurrency save in loq?

This experiment measures the wall time of a single `loq check` process in
each of six open-source checkouts. All variants use the built-in 500-line
limit. The checkout, configuration and output mode are fixed within each
comparison.

**Keep the Blood scanner serial for now.** Across the five checkouts with
over 5,000 files, it took 14.7% less time than uncached Rust. Adding four
workers to Blood increased wall time by 1.4% on the same five trees.
The stronger lead for repeated runs is caching. With a warm cache, Rust
was 2.57× as fast as serial Blood on those five trees.

## Results

Median wall time in milliseconds. Lower is better. The speedup column
divides uncached Rust time by serial Blood time. Links point to the exact
checkout for each row.

| Project | Files | Rust | Blood | Speedup | Blood, 4 workers | Rust, Rayon 1 | Rust, warm cache |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | 236 | 16.31 | 6.56 | 2.49× | 5.53 | 18.91 | 14.71 |
| [Prefect](https://github.com/PrefectHQ/prefect/tree/ce92d65ccc3f6abea0b0893897134230913ddc20) | 5,568 | 828.77 | 733.49 | 1.13× | 735.90 | 907.88 | 295.54 |
| [CPython](https://github.com/python/cpython/tree/083a1bfcfcf24b1467fcf45fa477f6d833af2656) | 5,691 | 798.75 | 715.81 | 1.12× | 699.50 | 871.76 | 266.42 |
| [React](https://github.com/facebook/react/tree/0572957be4b113c763d7345f58ccfa79de80bc0e) | 7,352 | 1,218.41 | 1,006.37 | 1.21× | 1,023.18 | 1,293.03 | 399.91 |
| [Ruff](https://github.com/astral-sh/ruff/tree/3c69e56f0b85d43579a2737c0bf00c62d9f86a3d) | 9,556 | 1,524.68 | 1,253.94 | 1.22× | 1,289.26 | 1,582.48 | 488.14 |
| [Airflow](https://github.com/apache/airflow/tree/575c0792779c532de9dd7a968b52466b4335327c) | 16,194 | 2,589.01 | 2,165.22 | 1.20× | 2,261.83 | 2,678.85 | 826.50 |

All five variants agreed on the reports for 44,597 files and 4,726
violations across the six repositories. [Raw timings and counts](timings.json)
include every measured trial. Cross-project comparisons use the geometric
mean of per-project median time ratios, weighting each project equally.
Including Flask brings the uncached speedup from 1.17× to 1.33×. Flask is
the one checkout where a change of a few milliseconds moves the ratio
substantially.

The four-worker prototype saved 16 ms on CPython and 1 ms on Flask. It
took 97 ms longer on Airflow. When checking just the root README of each
project, it was slower in every case, by 0.04–0.16 ms. See the
[single-file trials](readme-timings.json). They measure startup and checking
one explicit path without a Git subprocess or directory walk.

The next experiment should measure how a Blood cache handles unchanged
files, a single edit and a large change. If revisiting parallelism, profile
the walk and the file reads separately first. The experiment here only
parallelizes inspection after the walk finishes.

## What ran

* [Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75)
  [walks directories in parallel](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/walk.rs#L105-L118)
  using the `ignore` crate. It sorts and deduplicates paths before
  [checking files with Rayon](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/lib.rs#L137-L168).
* [Blood loq 0.1.0](../scan.blood) walks directories and immediately checks
  each new file on the calling thread.
* The [four-worker experiment](parallel.patch) collects paths during the
  same serial walk. Blood's `std.tasks.PoolTasks` then runs four workers
  using `std.tasks.run_workers`. Each worker checks every fourth path, builds
  its own report and returns it for merging. This measures the whole design,
  including path buffering, scheduling and merging. The ordinary executable
  stays serial.
* **Rust with one Rayon worker** sets `RAYON_NUM_THREADS=1`. The directory
  walker keeps its normal thread count. This isolates the file inspection
  pool while keeping the walk parallel.
* **Rust with a warm cache** runs the default command on an unchanged tree
  after populating `.loq_cache`. Every other variant uses `--no-cache`.
  In Rust this disables disk cache loading and saving.
  [The inspector](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/inspection.rs#L27-L90)
  still checks modification times and accesses an in-memory cache protected
  by a mutex. Blood has no results cache.

These implementation differences matter. A ratio between the two CLIs says
how long the user waited. It cannot isolate the effect of the programming
language or the compiler.

## Measurement

The machine was an 18-core Apple M5 Pro with 64 GiB of memory running macOS
26.7.3 on arm64. Both CLIs were built in release mode with Rust 1.99.1 and
Blood 0.0.19. The measured Blood source is
[`221654a`](https://github.com/jakekaplan/loq-blood/tree/221654a0fe14bf02c91aaeae9359f3178fa45233).

Before timing, the harness compares parsed JSON reports and exit statuses
for every variant. Only the version field is ignored. The timed commands
format plain text with stdout redirected to the null device. A run with
violations must exit 1. Empty reports, walk errors, stderr output and
unexpected exit codes stop the experiment.

Each median includes process startup and shutdown. The harness runs two
warmups followed by ten timed trials per variant for each tree and twelve
for the separate single-file experiment, rotating and reversing
their order. The OS file cache stays warm. Results on cold disks, different
hardware or partly changed trees can differ. Small differences can fall
within normal run-to-run variation.

## Reproduce

Run from the root of this repository. Use the Rust checkout at the revision
linked above in `../loq`. Both builds and the six pinned Git checkouts stay
under ignored paths. The benchmark reads source files and never runs code
from the six target projects.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood build -o ./loq
cargo build --release --locked -p loq --manifest-path ../loq/Cargo.toml --target-dir .blood/rust-target
export LOQ_RUST="$PWD/.blood/rust-target/release/loq"

experiment=$(mktemp -d .blood/parallel.XXXXXX)
cp *.blood package.lock "$experiment/"
git apply --directory="$experiment" benchmarks/parallel.patch
(
  cd "$experiment" &&
  blood --db "$PWD/.blood/store-main" test &&
  blood --db "$PWD/.blood/store-main" build -o ./loq
)

python3 scripts/bench_repos.py --fetch --rust-controls --parallel "$experiment/loq"
python3 scripts/bench_repos.py --readme-only --runs 12 --parallel "$experiment/loq"
```

The [harness](../scripts/bench_repos.py) saves raw wall times in milliseconds,
the report summary and the full Git revision for each project in
`.blood/timings.json` or `.blood/readme-timings.json`. Omit `--fetch` to reuse local checkouts. Omit
`--rust-controls` and `--parallel` to time just the two uncached CLIs.
