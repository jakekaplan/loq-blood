# loq in Blood

`loq` checks each file against a line limit or a token budget.
This [Blood](https://github.com/anomalyco/blood#get-started) port supports all
five commands from [Rust loq](https://github.com/jakekaplan/loq).

Suppose you want a 500-line limit, but `server.rs` already has 730 lines.
Run `loq baseline` to give that file a 730-line limit. Adding one more line
will fail the check. As you split up the file, `loq tighten` lowers its
limit and removes the exception once the file fits the project default.

## Build and run it

Install Blood 0.0.19 with the
[Blood setup instructions](https://github.com/anomalyco/blood#get-started), then
run these commands from the root of this checkout. The build creates `./loq`.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood check
blood test
blood build -o ./loq
./loq check --no-cache .
```

## Try all five commands

This example runs in a temporary directory. The first check exits with
status 1 because `demo.txt` exceeds the default limit by one line.

```sh
(
  set -e
  bin="$PWD/loq"
  demo=$(mktemp -d)
  cd "$demo"
  "$bin" init
  seq 501 > demo.txt
  "$bin" check -v || test "$?" -eq 1

  "$bin" baseline                 # Give demo.txt a 501-line limit.
  "$bin" check                    # The same file now passes.
  echo 502 >> demo.txt
  "$bin" relax --extra 8 demo.txt # Allow 8 more lines, for a limit of 510.
  seq 400 > demo.txt
  "$bin" tighten                  # The default now covers demo.txt.
)
```

`baseline` adds this rule to `loq.toml`. In the example, `relax` changes
`max_lines` to 510, and `tighten` removes the rule once the file shrinks to
400 lines.

```toml
[[rules]]
path = "demo.txt"
max_lines = 501
```

## Command reference

Use `./loq` from this checkout or `loq` after
[installing a local wheel](#install-a-local-wheel).

| Command | What it does |
|---|---|
| `loq check [PATH ...]` | Checks files or directories. Bare `loq` checks the current directory. `-` reads newline-separated paths from stdin. |
| `loq init` | Creates `loq.toml` unless it already exists. Adds `.loq_cache` to an existing `.gitignore`. |
| `loq baseline [--threshold N]` | Records current line counts for oversized files. Updates or removes existing exceptions under the current directory. |
| `loq relax [--extra N] [FILE ...]` | Raises limits for files that exceed their line budget. Use `--extra N` or `--buffer N` to allow another `N` lines. |
| `loq tighten [--threshold N]` | Lowers or removes per-file line limits. Never raises them. |

`baseline`, `relax`, and `tighten` read the current files and edit per-file
line limits in `loq.toml`. They leave glob rules and token budgets intact.
`--threshold N` overrides the default line limit for a single scan. If you
omit the file list, `relax` checks the current directory.

## Choose what to check

```sh
./loq check --output-format json count.blood
printf 'count.blood\nscan.blood\n' | ./loq check -
./loq check --staged
./loq check --diff HEAD
```

- `--staged` and `--diff HEAD` select paths across the Git repository and check
  the contents on disk, including any unstaged edits. Use one Git mode at a
  time, without paths or stdin.
- `-v` shows rule matches and skipped binary files.
- A clean check exits 0, violations exit 1, and configuration or usage errors
  exit 2. A missing path on the command line is an error. A missing path on
  stdin produces a warning.

## Configure limits and ignores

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

- The closest `loq.toml` in or above the current directory wins. Git modes start
  looking at the repository root.
- Without a config, the limit is 500 lines. A config with no default only checks
  paths that a rule covers.
- Globs are relative to the config directory, and the last matching rule wins.
  Each limit uses either lines or tokens.
- `loq` estimates tokens as bytes divided by four, rounded up.
- Explicitly named files bypass `.gitignore`, but `exclude` still applies.

## Tune caching and concurrency

- `check` stores line or token counts and flags binary files in `.loq_cache`.
  The cache lives next to `loq.toml` or in the scan root if there's no config.
  Reuse requires a match on the config, file size, inode, and timestamps.
- `loq` rebuilds corrupt or outdated caches. Rust and Blood fingerprint configs
  differently, so switching between them also rebuilds the cache.
- `--no-cache` skips cache reads and writes.
- Scans use one worker by default. Run `./loq check --threads 4` to walk
  directories and inspect files in parallel. You can use 1 to 32 workers.

See the [benchmarks on six repositories](benchmarks/README.md) for timings
with the cache disabled, on repeat checks, and after editing one file.

## Install a local wheel

You'll need Blood and Python with pip on macOS or Linux. The distribution is
named `loq-blood` and installs the native `loq` command. A separate environment
avoids collisions with a Rust installation.

```sh
python3 -m pip wheel --no-deps . -w dist
python3 -m venv .venv
.venv/bin/python -m pip install --no-index dist/*.whl
. .venv/bin/activate
loq --version
```

The [pre-commit hook](.pre-commit-hooks.yaml) builds from source with the same
backend, so Blood must be on `PATH` when you install the hook. CI builds and
tests local wheels on macOS and Linux. It skips Windows and doesn't publish
to PyPI.

## Work on the code

- [count.blood](count.blood) counts line breaks and bytes in 8 KiB chunks.
  [Its tests](count_tests.blood) swap the filesystem for `std.sys.MemFs`.
- [commands.blood](commands.blood) dispatches commands, while
  [main.blood](main.blood) selects inputs and supplies `std.tasks.PoolTasks`.
- [paths.blood](paths.blood) finds files. [scan.blood](scan.blood) merges worker
  reports and updates the [cache](cache.blood) after workers finish.
- [limits.blood](limits.blood) plans limit changes.
  [edit.blood](edit.blood) updates the TOML and validates it before replacing
  your config.

### Test compatibility with Rust loq

Build `./loq` first. You'll also need Python, Cargo, and a Git checkout of
[Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75)
in `../loq`, or you can point `LOQ_SOURCE` at one elsewhere.

```sh
blood lint
blood test -k 'token estimates' --engine vm --seeds 1024
python3 scripts/test_workflows.py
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
