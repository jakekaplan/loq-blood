# Working on blooq

Install [Blood 0.0.19](https://github.com/anomalyco/blood#get-started), Git,
and Python 3. Run `./test.sh` from the checkout to build and test the CLI.
The standard suite uses Python's standard library and works without Rust.

## Where things live

The layout follows Blood's [EasyRacer](https://github.com/anomalyco/blood/tree/v0.0.19/examples/easyracer)
and [LLM Gateway](https://github.com/anomalyco/blood/tree/v0.0.19/examples/llm-gateway)
examples. [package.blood](package.blood) points Blood at `src/`. The files
share the `loq` namespace, and native tests sit beside the code they cover.

| Path | Responsibility |
|---|---|
| [src/main.blood](src/main.blood) and [src/commands.blood](src/commands.blood) | Parse arguments, dispatch commands, and set exit codes. |
| [src/check/](src/check/) | Select paths, count lines and bytes, apply limits, cache measurements, and render reports. |
| [src/config/](src/config/) | Find and parse `loq.toml` and match path patterns. |
| [src/limits/](src/limits/) | Plan changes for `baseline`, `relax`, and `tighten`, then validate and save the TOML. |
| [tests/](tests/) | Run the compiled CLI in temporary directories and Git repositories. |
| [scripts/](scripts/) | Build wheels, compare against Rust, and run benchmarks. |
| [benchmarks/](benchmarks/) | Document the measurements and keep the raw samples. |

## Build and run

```sh
export PATH="$HOME/.blood/bin:$PATH"
./build.sh
./run.sh check --output-format json src/check/count.blood
```

`./build.sh` writes `blooq` in the checkout. Pass an output path to put the
binary elsewhere. Relative output paths are resolved from the directory
where you invoke the script. Both build and test scripts accept `BLOOD`
as the path to a compiler. To run directly from source during development,
use `blood run -- check src`.

## Test a change

Use `blood test` for the native suite. While working on one feature, filter
by part of a test name. For example, the token estimator has a property
test that you can run with more inputs.

```sh
blood check
blood test -k 'token estimates' --engine vm --seeds 1024
```

Put native tests in a sibling `*_tests.blood` file. See
[count_tests.blood](src/check/count_tests.blood) for in-memory file tests
and [commands_tests.blood](src/commands_tests.blood) for a complete CLI
workflow with captured output.

For behavior that needs a real filesystem, Git, or the worker pool, add a
case to [the CLI tests](tests/test_workflows.py). After building, you can
run just those tests.

```sh
python3 -m unittest discover -s tests -v
```

Set `LOQ_BLOOD` to test another executable, such as one installed from a
wheel. Before submitting changes, run `./test.sh`. [CI](.github/workflows/ci.yml)
runs that same command on macOS and Linux, tests the installed wheel,
and compares the CLI with Rust.

## Test compatibility with Rust loq

Build `./blooq` first. You'll also need Python, Cargo, and a Git checkout of
[Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75)
in `../loq`, or you can point `LOQ_SOURCE` at one elsewhere.

```sh
export LOQ_SOURCE="${LOQ_SOURCE:-$PWD/../loq}"
cargo build --release --locked -p loq --manifest-path "$LOQ_SOURCE/Cargo.toml" --target-dir .blood/rust-target
export LOQ_RUST="$PWD/.blood/rust-target/release/loq"
python3 scripts/compare.py
python3 scripts/upstream.py
```

- [The upstream runner](scripts/upstream.py) copies tracked Rust sources to a
  temporary directory and points the CLI test launcher at the Blood binary, so
  your reference checkout stays untouched. Its 116 integration tests keep the
  original assertions and snapshots.
- The 213 Rust unit tests exercise the reference libraries. Blood has
  its own native tests, including in-memory equivalents of many of those cases.
- [The direct comparison](scripts/compare.py) checks text, JSON, stderr, and exit
  status across 56 cases. It ignores the `version` field in JSON.
- When `file` and `.` select the same file, Blood counts it once. A separate
  regression test covers this difference. Unusual globs, ignore files,
  non-UTF-8 paths, diagnostic wording, and terminal styling can still differ
  from Rust loq.

## Publish a release

Before the first upload, add a [pending publisher](https://pypi.org/manage/account/publishing/)
on PyPI for project `blooq`. Choose GitHub, owner `jakekaplan`, repository
`blooq`, workflow `release.yml`, and environment `release`. GitHub Actions
uses this identity for subsequent uploads too.

1. Set the same version in `package.blood` and `src/main.blood`. Commit and
   push the changes to `main`, then wait for CI to pass.
2. Tag that commit and push the tag. For the first release, run
   `git tag v0.1.0` and `git push origin v0.1.0`.
3. Watch the [release workflow](https://github.com/jakekaplan/blooq/actions/workflows/release.yml).
   It checks the tag against the installed package, runs the compatibility
   suite, and publishes the tested macOS and Linux wheels to PyPI.
4. In a clean virtual environment, run `python -m pip install blooq` and
   check `blooq --version`.
