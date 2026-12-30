"""Check a manual candidate build against the selected Git commit."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import tarfile
import zipfile
from email.parser import BytesParser
from pathlib import Path


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def preflight(expected: str, tag: str, sha: str = "", ref: str = "") -> str:
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:rc\d+(?:\.post\d+)?)?", expected):
        raise ValueError("Expected a release or RC version")
    project = Path("pyproject.toml").read_text("utf8").split("[project]", 1)[1].split("\n[", 1)[0]
    runtime = Path("src/cursor_studio/__init__.py").read_text("utf8")
    for text, key in ((project, "version"), (runtime, "__version__")):
        if re.findall(rf'^{key}\s*=\s*"([^"]+)"\s*$', text, re.M) != [expected]:
            raise ValueError("Project, runtime and supplied versions must match")
    commit = git("rev-parse", "HEAD")
    if sha and sha != commit:
        raise ValueError("Dispatch SHA does not match checkout")
    if ref.startswith("refs/tags/"):
        if ref != "refs/tags/v" + expected:
            raise ValueError("Dispatch tag does not match version")
        tag = tag or ref[len("refs/tags/"):]
    if tag and (tag != "v" + expected or
                git("rev-parse", "--verify", "refs/tags/" + tag + "^{commit}") != commit):
        raise ValueError("Tag must name the exact version and point to this commit")
    return commit


def verify_packages(directory: Path, version: str) -> None:
    wheel, = directory.glob("*.whl")
    source, = directory.glob("*.tar.gz")
    if not wheel.name.startswith(f"cursor_studio-{version}-") or source.name != f"cursor_studio-{version}.tar.gz":
        raise ValueError("Unexpected package filenames")
    with zipfile.ZipFile(wheel) as archive:
        metadata = archive.read(f"cursor_studio-{version}.dist-info/METADATA")
    with tarfile.open(source) as archive:
        pkg_info = archive.extractfile(f"cursor_studio-{version}/PKG-INFO").read()
    for raw in (metadata, pkg_info):
        if BytesParser().parsebytes(raw).get_all("Version") != [version]:
            raise ValueError("Package metadata differs from requested version")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    expected = os.environ["EXPECTED_VERSION"]
    if args.dist:
        verify_packages(args.dist, expected)
    else:
        commit = preflight(expected, os.getenv("EXPECTED_TAG", ""), os.getenv("GITHUB_SHA", ""), os.getenv("GITHUB_REF", ""))
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
                print(f"commit={commit}", file=out)
        print(f"Checked {expected} at {commit}")
