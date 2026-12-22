"""Run the upstream test suite in an isolated source tree against the Blood executable."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUST = Path(os.environ.get("LOQ_SOURCE", ROOT.parent / "loq")).resolve()
BINARY = Path(os.environ.get("LOQ_BLOOD", ROOT / ("loq.exe" if os.name == "nt" else "loq")))
TARGET = ROOT / ".blood" / "upstream-target"


def main():
    if not BINARY.is_file():
        sys.exit("Build the Blood executable first.")
    # The CLI integration tests invoke loq via one macro. Redirect only that
    # launcher, preserving the original inputs, assertions and insta snapshots.
    with tempfile.TemporaryDirectory(prefix="loq-reference-") as temp:
        work = Path(temp)
        sources = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "Cargo.toml", "Cargo.lock", "crates"],
            cwd=RUST,
        )
        for name in sources.decode().split("\0"):
            if not name:
                continue
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((RUST / name).read_bytes())
        suite = work / "crates/loq_cli/tests"
        launch = 'cargo_bin_cmd!("loq")'
        redirects = 0
        for test in suite.rglob("*.rs"):
            code = test.read_text()
            if launch in code:
                redirects += code.count(launch)
                code = code.replace("use assert_cmd::cargo::cargo_bin_cmd;", "")
                code = code.replace(launch, 'assert_cmd::Command::new(env!("LOQ_BLOOD"))')
                test.write_text(code)
            if "cargo_bin_cmd!" in code:
                sys.exit(f"Unrecognized executable launcher in {test.name}")
        if not redirects:
            sys.exit("No CLI launchers were redirected to Blood")
        print(f"Redirected {redirects} CLI call sites to {BINARY.resolve()}", flush=True)
        env = dict(os.environ, CARGO_TARGET_DIR=str(TARGET), INSTA_UPDATE="no",
                   LOQ_BLOOD=str(BINARY.resolve()), GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull)
        # Library unit tests run the Rust reference. All CLI integration
        # tests launch Blood, including config mutations and Git fixtures.
        cmd = ["cargo", "test", "--locked", "--workspace", "--no-fail-fast", *sys.argv[1:]]
        return subprocess.run(cmd, cwd=work, env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
