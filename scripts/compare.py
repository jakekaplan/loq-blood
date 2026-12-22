"""Compare the local executable with Rust loq. Neither CLI writes its cache."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUST = Path(os.getenv("LOQ_SOURCE", ROOT.parent / "loq")).resolve()
FIXTURES = RUST / "crates/loq_cli/tests/fixtures"
REFERENCE = Path(os.getenv("LOQ_RUST", RUST / "target/debug/loq")).resolve()
CANDIDATE = ROOT / "loq"


def run(binary, directory, args, stdin):
    proc = subprocess.run(
        [binary, "check", "--no-cache", *args],
        cwd=directory, input=stdin, text=True, capture_output=True, timeout=30,
    )
    out = proc.stdout
    if "json" in args and proc.returncode in (0, 1):
        out = json.loads(out)
        del out["version"]
    return proc.returncode, out, proc.stderr


def cases():
    for directory in sorted(FIXTURES.iterdir()):
        if directory.is_dir():
            for flags in ([], ["--verbose"], ["--output-format", "json"]):
                yield directory, flags, ""
    yield FIXTURES / "all_ok", ["nonexistent.rs"], ""
    yield FIXTURES / "stdin", ["-"], "a.rs\nb.rs\n"
    yield FIXTURES / "stdin", ["-"], ""
    yield FIXTURES / "stdin", ["-", "--output-format", "json"], "a.rs\nmissing.rs\n"
    yield FIXTURES / "nested/src", ["--output-format", "json"], ""
    yield FIXTURES / "token_budget", ["code.rs", "code.rs"], ""
    yield FIXTURES / "token_budget", ["./code.rs", "."], ""
    yield RUST, ["--output-format", "json"], ""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "loq.toml").write_text(
            "default_max_lines = 1\nexclude = ['skip*']\n"
            "[[rules]]\npath = ['*.md', '*.txt']\nmax_tokens = 4096\n"
        )
        (work / "skip.txt").write_bytes(b"z" * 50000)
        (work / "binary").write_bytes(b"x" * 8191 + b"\0\n")
        (work / "late.bin").write_bytes(b"x" * 8192 + b"\0\nlast")
        (work / "lines").write_bytes(b"abc\r\n" * 10000 + b"unterminated")
        (work / 'a "quote".md').write_bytes(b"x" * 16385)
        (work / "boundary.txt").write_bytes(b"x" * 16384)
        yield work, ["--verbose"], ""
        yield work, ["--output-format", "json"], ""
        yield work, ["--output-format", "json", "-"], "boundary.txt\n" * 2048
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        sub = repo / "sub"
        sub.mkdir()
        (repo / "loq.toml").write_text("default_max_lines = 1\n")
        (sub / "loq.toml").write_text("default_max_lines = 10\n")
        (sub / "inside").write_text("one\ntwo\n")
        (repo / "new file").write_text("one\ntwo\n")

        def git(*args):
            subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=repo, check=True)

        git("init", "-q")
        git("config", "diff.relative", "true")
        git("add", ".")
        yield sub, ["--staged", "--output-format", "json"], ""
        git("-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--no-gpg-sign", "-qm", "Fixture")
        (repo / "new file").unlink()
        (sub / "inside").write_text("one\ntwo\nthree\n")
        yield sub, ["--diff", "HEAD", "--output-format", "json"], ""
        yield sub, ["--staged", "--output-format", "json"], ""


def main():
    if not REFERENCE.is_file() or not CANDIDATE.is_file():
        sys.exit("Build both binaries first (see README.md).")
    passed = failed = 0
    for directory, args, stdin in cases():
        expected = run(REFERENCE, directory, args, stdin)
        actual = run(CANDIDATE, directory, args, stdin)
        expected_code = (2,) if "nonexistent.rs" in args else (0, 1)
        if actual == expected and expected[0] in expected_code:
            passed += 1
        else:
            failed += 1
            print(f"Mismatch in {directory} {args!r}")
            print(f"  Rust  {expected!r}\n  Blood {actual!r}")
    # Rust counts both "code.rs" and "./code.rs" for overlapping operands.
    # Blood should check the same files as a single scan of the directory.
    directory = FIXTURES / "token_budget"
    if run(CANDIDATE, directory, ["code.rs", "."], "") != run(REFERENCE, directory, ["."], ""):
        sys.exit("Failed to deduplicate overlapping paths")
    print(f"{passed} matched, {failed} mismatched. Overlap regression passed.")
    return int(failed != 0)


if __name__ == "__main__":
    sys.exit(main())
