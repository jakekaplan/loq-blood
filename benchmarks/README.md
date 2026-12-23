# How much time does loq's cache save?

On React, a repeat check with Blood loq took **44.49 ms** with a warm cache
and **1,049.29 ms** with `--no-cache`. Across all six projects, Blood loq
checked unchanged files **13.72× as fast** with caching enabled.

How does that compare with Rust loq? With both caches warm, Blood was
**7.30× as fast as Rust** on unchanged repositories and **5.44× as fast**
after editing one file. With caching disabled, Blood was 1.19× as fast with
one worker and 1.28× as fast with four. These figures compare two builds
on one machine.

## Results

Each value is a median wall time in milliseconds, including process startup.
Lower is better.

"Uncached" means loq's cache is disabled with `--no-cache`. "Warm" means loq's
cache is populated and the tree is unchanged. The operating system's filesystem
cache stays warm in both cases. Rust always uses its default concurrency, and
Blood uses one worker unless marked otherwise.

| Repository | Files | Rust, uncached | Blood, uncached | Blood, uncached, 4 workers | Rust, warm | Blood, warm | Rust, one edit | Blood, one edit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | 236 | 15.08 | 7.02 | 5.57 | 13.96 | 4.58 | 13.50 | 4.67 |
| [Prefect](https://github.com/PrefectHQ/prefect/tree/ce92d65ccc3f6abea0b0893897134230913ddc20) | 5,568 | 771.68 | 754.31 | 717.62 | 317.69 | 37.37 | 222.09 | 41.30 |
| [CPython](https://github.com/python/cpython/tree/083a1bfcfcf24b1467fcf45fa477f6d833af2656) | 5,691 | 742.65 | 719.47 | 699.38 | 297.67 | 31.62 | 205.64 | 32.23 |
| [React](https://github.com/facebook/react/tree/0572957be4b113c763d7345f58ccfa79de80bc0e) | 7,352 | 1,137.54 | 1,049.29 | 990.99 | 441.51 | 44.49 | 318.31 | 44.62 |
| [Ruff](https://github.com/astral-sh/ruff/tree/3c69e56f0b85d43579a2737c0bf00c62d9f86a3d) | 9,556 | 1,414.65 | 1,307.66 | 1,250.04 | 524.63 | 56.00 | 389.71 | 56.72 |
| [Airflow](https://github.com/apache/airflow/tree/575c0792779c532de9dd7a968b52466b4335327c) | 16,194 | 2,387.29 | 2,217.74 | 2,173.62 | 859.19 | 128.90 | 691.77 | 130.20 |

## How to read the speedups

We divide the median times for each project, then take the geometric mean.
Each project gets equal weight. A value above 1× means the second option
was faster.

Flask has just 236 files, so a few milliseconds of startup time can make a
big difference. The middle column covers the five projects with more than
5,000 files. The last column includes Flask.

| Time ratio (geometric mean) | Five larger trees | All six |
|---|---:|---:|
| Rust / Blood, uncached | 1.06× | 1.19× |
| Rust / Blood with four workers, uncached | 1.10× | 1.28× |
| Blood with one worker / four workers, uncached | 1.04× | 1.07× |
| Rust / Blood, warm | 8.69× | 7.30× |
| Rust / Blood, after one edit | 6.17× | 5.44× |
| Blood uncached / Blood warm | 21.27× | 13.72× |

We timed edits in a separate run with one extra temporary file per project.
Compare Rust and Blood within that run. The lower Rust times in the edit
columns don't tell us whether editing a file makes a scan faster.

All five variants agreed on **44,597 files and 4,726 violations** across the
six unmodified repositories. The [full scans](parity.json) and
[scans after one edit](one-edit.json) include every timing and Git revision.

## Concurrency and cache design

Rust [walks directories concurrently](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/walk.rs#L105-L118)
with `ignore` and
[inspects files with Rayon](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/lib.rs#L137-L168).
Blood [splits the walk at directory boundaries](../src/check/paths.blood), then
[divides file checks among workers](../src/check/scan.blood) with
`std.tasks.run_workers`. Its workers read the same cache and return local
updates. The calling thread merges those results and writes the cache once if
anything changed.

On the five larger trees, four workers cut Blood's uncached wall time by about 4%
overall. That's small enough to fall within run-to-run variation, so one worker
remains the default. We didn't measure four workers with loq's cache enabled.

The two implementations differ in path handling, metadata calls, cache formats,
dependencies, and scheduling. These timings can't tell us how much each
contributes to the gap.

## Test setup

* The machine was an Apple M5 Pro with 18 cores and 64 GiB, running macOS 26.7.3
  on arm64.
* We compared release builds of
  [Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75),
  built with Rust 1.99.1, and
  [Blood loq 0.1.0](https://github.com/jakekaplan/loq-blood/tree/599c79f9204df0fd2189ec6cdfb1dddff02d032b),
  built with Blood 0.0.19.
* Scans used the default 500-line limit.
* Before timing, the [harness](../scripts/bench_repos.py) compares exit status
  and parsed JSON, excluding the version. It verifies warm-cache reports and
  checks that repeat scans leave cache timestamps unchanged.
* Each binary gets its own cache. The harness swaps cache files outside the timed
  region.
* Edit mode first checks that changing a temporary file from 500 to 501 lines
  adds one violation. During timing, the file alternates between 502 and 503
  lines before each round. Both CLIs see the same contents.
* Each variant gets two warmups and five timed trials, with execution order
  rotating and reversing. Timed runs format plain text and discard stdout.
* We didn't measure cold disks, the first run that builds the cache, or large
  change sets.

## Implementation size

| Measure at the tested revisions | Blood | Rust |
|---|---:|---:|
| Release executable size, bytes | 1,961,920 | 2,569,888 |
| Nonblank, non-comment application source lines | 1,182 | 2,924 |

The line counts exclude package manifests, dependencies, test files, Rust test
modules, benchmarks, and packaging. Rust's three crates also expose library APIs.
These numbers don't measure maintenance cost or test completeness.

## Reproduce the results

Check out the revisions above. Run these commands from the Blood checkout, with
the Rust checkout in `../loq`. The harness downloads pinned Git trees into
`.blood/bench-repos` and never runs code from the scanned projects. To reuse
downloaded trees, omit `--fetch`.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood build -o ./loq
cargo build --release --locked -p loq --manifest-path ../loq/Cargo.toml --target-dir .blood/rust-target
export LOQ_RUST="$PWD/.blood/rust-target/release/loq"
python3 scripts/bench_repos.py --fetch --one-edit --runs 5
python3 scripts/bench_repos.py --parity --runs 5
```

The scripts write `.blood/one-edit.json` and `.blood/parity.json`.

For historical results, see the
[earlier check-only experiment](https://github.com/jakekaplan/loq-blood/blob/45167807839e6eadb98e5f5a5113bd58d15d1088/benchmarks/README.md).
It documents the [prototype patch](parallel.patch),
[full-tree results](timings.json) and
[single-file results](readme-timings.json). Only apply that patch at the revision
listed in that report.
