"""Exercise the installed CLI against a real filesystem and worker pool."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("LOQ_BLOOD", ROOT / "blooq")).resolve()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / ".loq_cache"
        self.config = self.root / "loq.toml"
        self.config.write_text("default_max_lines = 1\n")
        self.env = dict(os.environ, NO_COLOR="1", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull)

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "core.hooksPath=/dev/null", *args],
            cwd=self.root, env=self.env, capture_output=True, timeout=15, check=True,
        )

    def cli(self, *args, code=0, cwd=None, stdin=""):
        proc = subprocess.run(
            [BINARY, *args], cwd=cwd or self.root, input=stdin, text=True,
            capture_output=True, timeout=15, env=self.env,
        )
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        if code != 2:
            self.assertEqual(proc.stderr, "")
        return proc.stdout if code != 2 else proc.stderr

    def report(self, *args, **kwargs):
        return json.loads(self.cli("check", "--output-format", "json", *args, **kwargs))

    def test_staged_selects_files_repo_wide_but_reads_current_contents(self):
        self.git("init", "-q")
        self.git("config", "diff.relative", "true")
        child = self.root / "child"
        child.mkdir()
        (child / "loq.toml").write_text("default_max_lines = 100\n")
        (child / "untracked").write_text("one\ntwo\n")
        file = self.root / "staged file"
        file.write_text("one\n")
        self.git("add", "staged file")
        file.write_text("one\ntwo\n")
        report = self.report("--staged", cwd=child, code=1)
        self.assertEqual(report["summary"]["files_checked"], 1)
        self.assertEqual(report["violations"][0]["path"], "../staged file")
        self.assertEqual(report["violations"][0]["lines"], 2)
        self.assertTrue(self.cache.is_file())
        self.assertFalse((child / ".loq_cache").exists())

    def test_diff_ignores_deleted_and_unchanged_files(self):
        self.git("init", "-q")
        for name in ("unchanged", "deleted", "edited"):
            (self.root / name).write_text("one\ntwo\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")
        self.assertEqual(self.report("--diff", "HEAD")["summary"]["files_checked"], 0)
        (self.root / "deleted").unlink()
        (self.root / "edited").write_text("one\ntwo\nthree\n")
        report = self.report("--diff", "HEAD", code=1)
        self.assertEqual(report["summary"]["files_checked"], 1)
        self.assertEqual([v["path"] for v in report["violations"]], ["edited"])
        self.assertEqual(report["skip_warnings"], [])
        self.assertIn("git diff failed", self.cli("check", "--diff", "bad-ref", code=2))

    def test_warm_parallel_read_and_edit(self):
        for name in ("a", "b", "c", "d"):
            path = self.root / name
            path.mkdir()
            (path / "file").write_text("abc\n")
            (path / "hidden").write_bytes(b"x\0")
        expected = self.report("--no-cache")
        self.assertFalse(self.cache.exists())
        self.assertEqual(expected["summary"]["passed"], 4)
        self.assertEqual(expected["summary"]["skipped"], 4)
        self.assertEqual(self.report("--threads", "4"), expected)
        original = self.cache.stat()
        self.assertEqual(self.report(), expected)
        self.assertEqual(self.cache.stat().st_mtime_ns, original.st_mtime_ns)
        self.assertEqual(self.cache.stat().st_ino, original.st_ino)
        file = self.root / "c/file"
        old = file.stat()
        # Replacing a file can preserve both the byte count and its mtime.
        other = self.root / "other"
        other.write_text("a\nb\n")
        os.utime(other, ns=(old.st_atime_ns, old.st_mtime_ns))
        other.replace(file)
        changed = self.report("--threads", "3", code=1)
        self.assertEqual(changed, self.report("--no-cache", code=1))
        self.assertEqual([v["path"] for v in changed["violations"]], ["c/file"])
        self.assertEqual(self.report(code=1), changed)

    def test_no_cache_never_uses_or_modifies_existing_entries(self):
        (self.root / "x").write_text("abc\n")
        self.report()
        data = json.loads(self.cache.read_text())
        data["entries"]["x"]["result"]["Text"] = 777
        self.cache.write_text(json.dumps(data))
        before = self.cache.read_bytes()
        self.assertEqual(self.report("--no-cache")["summary"]["passed"], 1)
        self.assertEqual(before, self.cache.read_bytes())
        self.assertEqual(self.report(code=1)["violations"][0]["lines"], 777)

    def test_metric_change_old_and_broken_cache(self):
        (self.root / "x").write_text("abcdefghi")
        self.report()
        self.config.write_text("default_max_tokens = 2\n")
        for bad in (None, b'{"version":1}', b'{}', b'[invalid', b'\xff'):
            if bad:
                self.cache.write_bytes(bad)
            report = self.report(code=1)
            self.assertEqual(report["violations"][0]["tokens"], 3)
            self.assertEqual(json.loads(self.cache.read_bytes())["version"], 2)

    def test_never_overwrite_cache_symlink(self):
        other = self.root / "private"
        other.write_text("unchanged")
        self.cache.symlink_to(other)
        self.assertEqual(self.report()["summary"]["passed"], 1)
        self.assertTrue(self.cache.is_symlink())
        self.assertEqual(other.read_text(), "unchanged")

    def test_respect_ignore_and_prune_subtrees(self):
        (self.root / ".gitignore").write_text("*.tmp\n!keep.tmp\n")
        for child in ("a", "b"):
            folder = self.root / child
            folder.mkdir()
            (folder / ".gitignore").write_text("skip\n")
            for name in ("ignored.tmp", "keep.tmp", "skip", "read"):
                (folder / name).write_text("x\ny\n")
            for reserved in (".git", ".loq_cache", "loq.toml"):
                (folder / "nested" / reserved).mkdir(parents=True)
                (folder / "nested" / reserved / "never").write_text("x\ny\n")
        (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        serial = self.report("--no-cache", code=1)
        self.assertEqual(self.report("--threads", "4", code=1), serial)
        paths = [v["path"] for v in serial["violations"]]
        self.assertEqual(paths, [".gitignore", "a/keep.tmp", "a/read", "b/keep.tmp", "b/read"])
        self.assertEqual(self.report("a/ignored.tmp", code=1)["summary"]["violations"], 1)

    def test_cli_input_and_worker_limits(self):
        (self.root / " name ").write_text("x\ny\n")
        for flag in ("-", "--stdin"):
            report = self.report(flag, stdin=" name \r\n name \n\n", code=1)
            self.assertEqual([v["path"] for v in report["violations"]], [" name "])
        for count in ("0", "33", "-1", "oops"):
            self.assertIn("threads", self.cli("check", "--threads", count, code=2))
        for command in ("check", "init", "baseline", "tighten", "relax"):
            self.assertIn("blooq " + command, self.cli("help", command))

    def test_config_edit_round_trip(self):
        self.config.write_bytes(b"default_max_lines = 1 # note\r\n")
        self.config.chmod(0o600)
        child = self.root / "child"
        child.mkdir()
        (child / "loq.toml").mkdir()
        name = 'a[0]"x'
        file = child / name
        file.write_text("one\ntwo\nthree\n")
        self.cli("baseline", cwd=child)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)
        self.assertIn(b"# note\r\n", self.config.read_bytes())
        self.assertIn("max_lines = 3", self.config.read_text())
        self.assertEqual(self.report(cwd=child)["summary"]["passed"], 1)
        file.write_text("one\ntwo\nthree\nfour\n")
        self.cli("tighten", cwd=child)
        self.assertIn("max_lines = 3", self.config.read_text())
        self.cli("relax", "--buffer=2", name, cwd=child)
        self.assertIn("max_lines = 6", self.config.read_text())
        self.cli("tighten", cwd=child)
        self.assertIn("max_lines = 4", self.config.read_text())
        file.write_text("short")
        self.cli("tighten", cwd=child)
        self.assertNotIn("[[rules]]", self.config.read_text())
        self.assertIn("No changes", self.cli("baseline", cwd=child))

    def test_extend_inline_rules_with_a_trailing_comma_and_nested_paths(self):
        original = 'default_max_lines = 1\nrules = [{path = ["*.md", "*.txt"], max_tokens = 2},'
        self.config.write_text(original + "] # keep\n")
        for name in ("a[0]", "b", "doc.md"):
            (self.root / name).write_text("a\nb\n")
        self.cli("baseline")
        text = self.config.read_text()
        self.assertTrue(text.startswith(original))
        self.assertTrue(text.endswith("] # keep\n"))
        self.assertEqual(self.report("--no-cache")["summary"]["passed"], 3)
        self.assertIn("No changes", self.cli("baseline"))
        (self.root / "b").write_text("1\n2\n3\n")
        self.cli("relax", "--extra", "1", "b")
        self.assertEqual(self.report("--no-cache")["summary"]["passed"], 3)
        (self.root / "b").write_text("1\n")
        self.cli("tighten")
        self.assertNotIn('path = "b"', self.config.read_text())
        self.assertEqual(self.report("--no-cache")["summary"]["passed"], 3)

    def test_invalid_config_never_modified(self):
        for invalid in (b"\xff", b"[[rules]", b"default_max_lines = -1\n"):
            self.config.write_bytes(invalid)
            for command in ("init", "baseline", "relax", "tighten"):
                self.cli(command, code=2)
                self.assertEqual(self.config.read_bytes(), invalid)


if __name__ == "__main__":
    unittest.main()
