"""Build a platform wheel that installs the standalone Blood executable."""

import platform
import re
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from wheel.wheelfile import WheelFile

ROOT = Path(__file__).resolve().parents[1]


def platform_tag(binary):
    if sys.platform == "darwin":
        # The compiler may target an older OS than the host running pip.
        build = subprocess.check_output(["xcrun", "vtool", "-show-build", binary], text=True)
        minimum = re.search(r"\bminos (\d+)\.(\d+)", build)
        if not minimum:
            raise RuntimeError("Missing macOS deployment target")
        major, minor = minimum.groups()
        return f"macosx_{major}_{minor}_{platform.machine()}"
    if sys.platform == "linux":
        return sysconfig.get_platform().replace("-", "_").replace(".", "_")
    raise RuntimeError("Wheel builds currently support macOS and Linux")


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "loq"
        subprocess.run(["blood", "build", "-o", binary], cwd=ROOT, check=True)
        version = subprocess.check_output([binary, "--version"], text=True).strip().split()[1]
        stem = f"loq_blood-{version}"
        tag = f"py3-none-{platform_tag(binary)}"
        name = f"{stem}-{tag}.whl"
        info = f"{stem}.dist-info"
        with WheelFile(str(Path(wheel_directory) / name), "w") as wheel:
            wheel.write(str(binary), f"{stem}.data/scripts/loq")
            wheel.write(str(ROOT / "LICENSE"), f"{info}/licenses/LICENSE")
            wheel.writestr(f"{info}/METADATA", (
                "Metadata-Version: 2.4\n"
                "Name: loq-blood\n"
                f"Version: {version}\n"
                "Summary: Check files against line limits and estimated token budgets with Blood\n"
                "License-Expression: MIT\n"
                "License-File: LICENSE\n"
                "Project-URL: Source, https://github.com/jakekaplan/loq-blood\n"
                "Description-Content-Type: text/markdown\n\n"
                + (ROOT / "README.md").read_text(encoding="utf-8")
            ))
            wheel.writestr(f"{info}/WHEEL", (
                "Wheel-Version: 1.0\n"
                "Generator: loq-blood\n"
                "Root-Is-Purelib: false\n"
                f"Tag: {tag}\n"
            ))
    return name
