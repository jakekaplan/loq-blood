# blooq

`blooq` checks files against line limits and estimated token budgets. It's a
[Blood](https://github.com/anomalyco/blood#get-started) port of
[Rust loq](https://github.com/jakekaplan/loq) with the same five subcommands.
It reads your existing `loq.toml` and installs alongside `loq`.

## Install

```sh
pip install blooq
blooq check
```

Or run `uv tool install blooq` to keep the CLI in its own environment.
The wheels include the native executable for Apple Silicon Macs and
glibc-based Linux on x86-64 and ARM64. You only need Blood to build from source.

Suppose you want a 500-line limit, but `server.rs` already has 730 lines.
Run `blooq baseline` to give that file a 730-line limit. Adding one more line
will fail the check. As you split up the file, `blooq tighten` lowers its
limit and removes the exception once the file fits the project default.

## Build and run it

Install [Blood 0.0.19](https://github.com/anomalyco/blood#get-started) and
run these commands from the root of this checkout.

```sh
./build.sh
./run.sh check --no-cache .
```

`build.sh` fetches the locked dependencies and builds `./blooq`. The launcher
uses your current directory, so you can also run `/path/to/blooq/run.sh`
from a different project. It builds the binary if it's missing. After
editing the source, rerun `./build.sh` or `./test.sh`.

## Try all five commands

This example runs in a temporary directory. The first check exits with
status 1 because `demo.txt` exceeds the default limit by one line.

```sh
(
  set -e
  bin="$PWD/blooq"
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

Use `blooq` after installation or `./blooq` from a source build.

| Command | What it does |
|---|---|
| `blooq check [PATH ...]` | Checks files or directories. Bare `blooq` checks the current directory. `-` reads newline-separated paths from stdin. |
| `blooq init` | Creates `loq.toml` unless it already exists. Adds `.loq_cache` to an existing `.gitignore`. |
| `blooq baseline [--threshold N]` | Records current line counts for oversized files. Updates or removes existing exceptions under the current directory. |
| `blooq relax [--extra N] [FILE ...]` | Raises limits for files that exceed their line budget. Use `--extra N` or `--buffer N` to allow another `N` lines. |
| `blooq tighten [--threshold N]` | Lowers or removes per-file line limits. Never raises them. |

`baseline`, `relax`, and `tighten` read the current files and edit per-file
line limits in `loq.toml`. They leave glob rules and token budgets intact.
`--threshold N` overrides the default line limit for a single scan. If you
omit the file list, `relax` checks the current directory.

## Choose what to check

```sh
blooq check --output-format json src/check/count.blood
printf 'src/check/count.blood\nsrc/check/scan.blood\n' | blooq check -
blooq check --staged
blooq check --diff HEAD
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
  Each limit uses either lines or tokens. Use `[0-9]` for a digit. As in Rust
  loq, `[[:digit:]]` has no special meaning as a POSIX character class.
- You can write rules as `[[rules]]` tables or an inline array such as
  `rules = [{ path = "src/*.rs", max_lines = 300 }]`. The commands that edit
  limits keep the existing form, including when you start with `rules = []`.
- `blooq` estimates tokens as bytes divided by four, rounded up.
- Explicitly named files bypass `.gitignore`, but `exclude` still applies.

## Tune caching and concurrency

- `check` stores line or token counts and flags binary files in `.loq_cache`.
  The cache lives next to `loq.toml` or in the scan root if there's no config.
  Reuse requires a match on the config, file size, inode, and timestamps.
- `blooq` rebuilds corrupt or outdated caches. Rust and Blood fingerprint configs
  differently, so switching between them also rebuilds the cache.
- `--no-cache` skips cache reads and writes.
- Scans use one worker by default. Run `blooq check --threads 4` to walk
  directories and inspect files in parallel. You can use 1 to 32 workers.

See the [benchmarks on six repositories](benchmarks/README.md) for timings
with the cache disabled, on repeat checks, and after editing one file.

## Install a local wheel

To try a local build before publishing, run these commands from the checkout.

```sh
python3 -m pip wheel --no-deps . -w dist
python3 -m venv .venv
.venv/bin/python -m pip install --no-index dist/blooq-*.whl
.venv/bin/blooq --version
```

The [pre-commit hook](.pre-commit-hooks.yaml) builds from source with the same
backend, so you'll need Blood when you install the hook.

## Test and contribute

Run the standalone suite from the repository root with Blood, Git, and
Python 3 installed.

```sh
./test.sh
```

This builds the CLI, runs the native Blood tests, checks this repository
with blooq, and runs the CLI tests in temporary projects. The
[contributor guide](CONTRIBUTING.md) maps the source tree and explains
how to run individual tests and the optional Rust compatibility suite.
