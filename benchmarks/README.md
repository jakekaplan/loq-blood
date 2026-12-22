# How much time does caching save?

On the five checkouts with more than 5,000 files, **Blood was 8.69× as fast
as Rust on an unchanged tree and 6.17× as fast after editing one file**.
With the loq cache disabled, the difference narrowed to 1.06× with one
Blood worker and 1.10× with four. These ratios compare specific builds on
one machine. They say little about the languages in isolation.

## Results

The values below are median wall times in milliseconds, including process
startup. Lower is better. Rust uses its default concurrency throughout.
Blood uses one worker unless marked otherwise.

| Repository | Files | Rust uncached | Blood uncached | Blood uncached, 4 workers | Rust warm | Blood warm | Rust after edit | Blood after edit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | 236 | 15.08 | 7.02 | 5.57 | 13.96 | 4.58 | 13.50 | 4.67 |
| [Prefect](https://github.com/PrefectHQ/prefect/tree/ce92d65ccc3f6abea0b0893897134230913ddc20) | 5,568 | 771.68 | 754.31 | 717.62 | 317.69 | 37.37 | 222.09 | 41.30 |
| [CPython](https://github.com/python/cpython/tree/083a1bfcfcf24b1467fcf45fa477f6d833af2656) | 5,691 | 742.65 | 719.47 | 699.38 | 297.67 | 31.62 | 205.64 | 32.23 |
| [React](https://github.com/facebook/react/tree/0572957be4b113c763d7345f58ccfa79de80bc0e) | 7,352 | 1,137.54 | 1,049.29 | 990.99 | 441.51 | 44.49 | 318.31 | 44.62 |
| [Ruff](https://github.com/astral-sh/ruff/tree/3c69e56f0b85d43579a2737c0bf00c62d9f86a3d) | 9,556 | 1,414.65 | 1,307.66 | 1,250.04 | 524.63 | 56.00 | 389.71 | 56.72 |
| [Airflow](https://github.com/apache/airflow/tree/575c0792779c532de9dd7a968b52466b4335327c) | 16,194 | 2,387.29 | 2,217.74 | 2,173.62 | 859.19 | 128.90 | 691.77 | 130.20 |

The five original-tree variants agreed on **44,597 files and 4,726
violations**. [Original-tree samples](parity.json) and [one-edit samples](one-edit.json)
include every trial and commit SHA. Each one-edit tree includes one extra
temporary text file.

| Geometric mean of per-project speedups | Five larger trees | All six |
|---|---:|---:|
| Rust time / Blood time, both uncached | 1.06× | 1.19× |
| Rust time / Blood time with four workers, both uncached | 1.10× | 1.28× |
| One Blood worker / four Blood workers, both uncached | 1.04× | 1.07× |
| Rust time / Blood time, both warm | 8.69× | 7.30× |
| Rust time / Blood time, both after one edit | 6.17× | 5.44× |
| Blood uncached / Blood warm | 21.27× | 13.72× |

Each project gets equal weight. Flask is shown separately in the aggregate
because it has just 236 files and startup costs can strongly influence the
ratio. The edit experiment ran separately, so compare Rust and Blood within
each workload. In particular, the lower Rust times in the edit run do not
show that editing a file speeds up a scan.

## Concurrency and cache design

Rust [walks directories concurrently](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/walk.rs#L105-L118)
with `ignore` and [inspects files with Rayon](https://github.com/jakekaplan/loq/blob/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75/crates/loq_fs/src/lib.rs#L137-L168).
Blood [splits a walk at directory boundaries](../paths.blood) and then
[divides file checks among workers](../scan.blood) with `std.tasks.run_workers`.
Workers read the same cache and return local updates. The calling thread
merges their results and writes the cache once, only if there were changes.

Four workers reduced uncached wall time on the five larger trees by about
4% overall. Keep one as the default for now. A few percentage points can
fall within run-to-run variation. This run did not measure four workers
with the disk cache enabled.

The implementations differ in path handling, metadata calls, cache formats,
dependencies and scheduling. The measurements do not isolate which design
decision caused the performance gap. A useful next experiment would profile
file discovery, path resolution, cache lookup and reporting separately.

## What ran

* Apple M5 Pro, 18 cores, 64 GiB, macOS 26.7.3 on arm64.
* [Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75)
  with Rust 1.99.1 and [Blood loq 0.1.0](https://github.com/jakekaplan/loq-blood/tree/599c79f9204df0fd2189ec6cdfb1dddff02d032b)
  with Blood 0.0.19. Both used release builds.
* Default 500-line limit. The [harness](../scripts/bench_repos.py) compares
  exit status and parsed JSON excluding version before timing. It verifies
  warm-cache reports and checks that repeat scans leave cache timestamps
  unchanged. Cache files are swapped outside the timed region to give each
  binary its own independent cache.
* The edit mode first checks that changing a temporary file from 500 to
  501 lines adds one violation. During timing it alternates between 502 and
  503 lines before each round. Both CLIs see the same file contents.
* Two warmups and five timed trials per variant. Execution order rotates
  and reverses. Timed runs format plain text with stdout discarded. The OS
  filesystem cache stays warm even when `--no-cache` bypasses loq's cache.
  Cold disks, initial cache population and large change sets are unmeasured.

## Implementation size

At the measured revisions, the release executables were 1,961,920 bytes
for Blood and 2,569,888 bytes for Rust. The application source contained
1,182 nonblank, non-comment lines in Blood and 2,924 in Rust. The counts
exclude package manifests, dependencies, test files, Rust test modules,
benchmarks and packaging. Rust's three crates also expose library APIs.
The numbers describe these implementations and do not measure maintenance
cost or test completeness.

## Reproduce

Use the revisions above. Run from the Blood checkout with the Rust tree
in `../loq`. The harness downloads pinned Git trees under `.blood/bench-repos`
and never runs code from the scanned projects. Omit `--fetch` to reuse them.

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
The [earlier check-only experiment](https://github.com/jakekaplan/loq-blood/blob/45167807839e6eadb98e5f5a5113bd58d15d1088/benchmarks/README.md)
documents the historical [prototype patch](parallel.patch), [full-tree results](timings.json)
and [single-file results](readme-timings.json). Apply that patch only at
the revision listed in that report.
