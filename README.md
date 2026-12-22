# loq in Blood

An experimental port of [loq](https://github.com/jakekaplan/loq)'s `check` command.
The scanner, configuration parser, CLI and reports run in Blood. Python is only
needed for comparing the binaries.

## Run it

With [Blood](https://github.com/anomalyco/blood#get-started) 0.0.19 installed,
run these commands from this directory.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood test
blood build -o ./loq
./loq check .
./loq check --output-format json count.blood
printf 'count.blood\nscan.blood\n' | ./loq check -
```

For a quick demo of both limits, use the existing Rust fixture. The subshell
runs the binary from the fixture directory so it picks up that directory's
`loq.toml`. Expect two violations and exit code 1.

```sh
bin="$PWD/loq"
(cd ../loq/crates/loq_cli/tests/fixtures/token_budget && "$bin" check -v)
```

Use `check --staged` or `check --diff HEAD` in a Git repository. Git selects
the paths across the repository and loq reads the working tree contents.
These flags are mutually exclusive and cannot be combined with paths or stdin.

A clean check exits 0. Violations exit 1. Usage and configuration errors exit 2.
A missing explicit path is an error. Missing files listed on stdin are skipped
with a warning. Use `-v` to see binary skips and the rule behind each violation.

## Configure limits

The CLI looks for the nearest `loq.toml` starting at the working directory.
Git modes start at the repository root. With no config, the limit is 500 lines.
A config without a default checks only files that match a rule.

```toml
default_max_lines = 500
respect_gitignore = true
exclude = ["**/generated/**"]
fix_guidance = "Split the file or trim the prompt."

[[rules]]
path = ["**/*.blood", "**/*.rs"]
max_lines = 300

[[rules]]
path = "prompts/**/*.md"
max_tokens = 8000
```

Globs are relative to the config directory. The last matching rule wins.
Use one metric per limit. Tokens are estimated as the byte count divided by
four, rounded up. Explicit files bypass `.gitignore` and still honor `exclude`.

## Learn the code

1. Start with [count.blood](count.blood) and [its tests](count_tests.blood).
   `inspect` declares `needs { std.sys.Fs }`. The tests supply `std.sys.MemFs`
   to check binary detection and line endings without touching disk.
2. Read [config.blood](config.blood) for TOML validation, typed errors and
   rule precedence. [scan.blood](scan.blood) walks directories and builds a report.
3. Follow [main.blood](main.blood) into [git.blood](git.blood) and
   [output.blood](output.blood). [main_tests.blood](main_tests.blood) exercises the
   entry point with simulated arguments, stdin and stdout.

Try changing the token estimate and running the property test. Blood 0.0.19
uses the VM for generated inputs. Plain `blood test` chooses the appropriate
engine for each test.

```sh
blood test -k 'token estimates' --engine vm --seeds 1024
blood check
blood lint
```

## Compare with Rust

See the [repository benchmarks](benchmarks/README.md) for timings on Flask,
React, Ruff, Prefect, CPython and Airflow. They include a four-worker Blood
experiment, a one-worker Rayon control and repeat scans with Rust's cache.

The scripts expect the Rust checkout at `../loq`. Build the reference under
the ignored `.blood` directory to keep build outputs separate.

```sh
cargo build --release --locked -p loq --manifest-path ../loq/Cargo.toml --target-dir .blood/rust-target
export LOQ_RUST="$PWD/.blood/rust-target/release/loq"
python3 scripts/compare.py
python3 scripts/bench.py
```

The comparison checks exit status, stderr, text and parsed JSON, ignoring
only the version field in JSON. It includes the Rust fixtures, a temporary Git
repository, buffer boundaries and a scan of the Rust checkout. One deliberate
difference has a separate regression test. When both `file` and `.` select
the same file, Blood counts it once.

The benchmark compares release binaries with the loq cache disabled. It checks
that reports agree, runs two warmups, then alternates execution order for
20 timed runs. Medians include process startup. The operating system can cache
the files. These small workloads do not predict performance on every repository.

## Scope

This version scans serially and reads each file on every invocation.
`--no-cache` is accepted for compatibility. The Rust CLI still handles
`init`, `baseline`, `relax` and `tighten`. Blood's walker and glob matcher may
differ from Rust on unusual patterns, symlinks and ignore files. Error wording
and terminal styling also differ. No system-wide command is installed.
