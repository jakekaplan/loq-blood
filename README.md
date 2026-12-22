# loq in Blood

A native [Blood](https://github.com/anomalyco/blood#get-started) port of
[loq](https://github.com/jakekaplan/loq). Enforce line limits and approximate
token budgets, set a baseline for an existing project, and tighten limits as
files shrink. All five commands run in Blood.

## Build and try it

Install Blood 0.0.19 using the [Blood setup instructions](https://github.com/anomalyco/blood#get-started).
From this checkout, run the following commands.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood check
blood test
blood build -o ./loq
./loq check .
./loq check --output-format json count.blood
printf 'count.blood\nscan.blood\n' | ./loq check -
```

To see how the commands work together, try this in a temporary directory.
The first check reports a violation. The second passes with the exact rule
that `baseline` added. After the file shrinks, `tighten` removes the rule.

```sh
bin="$PWD/loq"
(
  cd "$(mktemp -d)" || exit 1
  "$bin" init
  printf 'default_max_lines = 2\n' > loq.toml
  printf 'one\ntwo\nthree\n' > demo.txt
  "$bin" check -v
  "$bin" baseline
  cat loq.toml
  "$bin" check
  printf 'one\n' > demo.txt
  "$bin" tighten
  cat loq.toml
)
```

## Commands

| Command | Behavior |
|---|---|
| `loq check [PATH ...]` | Scan files or directories. Bare `loq` checks the current directory. Use `-` for newline-separated paths on stdin. |
| `loq init` | Create `loq.toml` in the current directory. Refuse to overwrite an existing config. Add `.loq_cache` to an existing `.gitignore`. |
| `loq baseline [--threshold N]` | Set exact line limits for files over their ordinary budget. Update or remove previous exceptions in scope. |
| `loq relax [--extra N] [FILE ...]` | Raise limits for current line violations, optionally adding headroom. `--buffer` is an alias for `--extra`. |
| `loq tighten [--threshold N]` | Lower or remove existing exact line limits. Never increase them. |

The last four commands write configuration. Run them in the project or
subdirectory you want to manage. The maintenance commands read current file
contents and preserve token rules and glob rules. Use `[[rules]]` tables for
editable exceptions.

`check --staged` and `check --diff HEAD` select paths across a Git repository
and inspect their current working tree contents. Choose one Git mode and
omit path operands. Use `-v` to see rule matches and binary skips.
A clean check exits 0. Violations exit 1. Configuration and usage errors
exit 2. A missing explicit path is an error. A missing stdin path is a warning.

## Configure limits

The closest `loq.toml` in or above the current directory wins. Git modes
start at the repository root. Without a config, the default is 500 lines.
A config without a default checks only paths covered by a rule.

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
Use one metric per limit. Tokens are estimated as bytes divided by four,
rounded up. Explicit files bypass `.gitignore` and still honor `exclude`.

## Caching and concurrency

`check` caches successful measurements and binary skips in `.loq_cache`
alongside the config or in the scan root. Reuse requires a matching config,
file size, inode and timestamps. Corrupt or outdated caches are rebuilt.
Use `--no-cache` to skip both reads and writes. Rust and Blood use different
config fingerprints, so switching implementations rebuilds the cache.

The default uses a single worker. Try `./loq check --threads 4` to parallelize
directory traversal and file inspection with Blood's task pool. The allowed
range is 1–32. See [measurements on six repositories](benchmarks/README.md)
for uncached checks, repeat checks and checks following an edit.

## Read the implementation

* [count.blood](count.blood) counts line breaks and bytes in 8 KiB chunks.
  [Its tests](count_tests.blood) replace the filesystem with `std.sys.MemFs`.
* [commands.blood](commands.blood) dispatches commands. [main.blood](main.blood)
  selects inputs and supplies `std.tasks.PoolTasks`.
* [paths.blood](paths.blood) discovers files. [scan.blood](scan.blood) merges
  worker reports and updates the [cache](cache.blood) after workers finish.
* [limits.blood](limits.blood) plans changes. [edit.blood](edit.blood) updates
  the TOML and validates the result before replacing the config.

## Compatibility tests

Use [Rust loq 0.2.0](https://github.com/jakekaplan/loq/tree/b20f9da53d771af3e3a767b64c2d6f25e1bd4c75)
in `../loq`, or set `LOQ_SOURCE` to its Git checkout. These commands assume
the Blood executable was built above.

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

[The upstream runner](scripts/upstream.py) copies tracked Rust sources into a
temporary directory and redirects the CLI test launcher to the Blood binary.
The 116 integration tests use the original assertions and snapshots. The 213
Rust unit tests exercise the reference libraries. Blood has its own native
tests, including in-memory equivalents of many of those cases. The reference
checkout stays untouched.

[Direct comparison](scripts/compare.py) checks text, JSON, stderr and exit
status on 56 cases, ignoring the JSON version. Blood counts overlapping
`file` and `.` operands once, covered by a separate regression test. Unusual
globs, ignore files, non-UTF-8 paths, diagnostic wording and terminal styling
can still differ.

## Install via a local wheel

Building a wheel requires Blood and Python with pip on macOS or Linux.
The distribution is named `loq-blood` and installs the native `loq` command.
Use a separate environment to avoid colliding with a Rust installation.

```sh
python3 -m pip wheel --no-deps . -w dist
python3 -m venv .venv
.venv/bin/python -m pip install --no-index dist/*.whl
.venv/bin/loq --version
```

The [pre-commit hook](.pre-commit-hooks.yaml) builds from source with the
same backend. Blood must be available on PATH when the hook is installed.
Windows builds and publishing wheels to PyPI are outside the current CI jobs.
