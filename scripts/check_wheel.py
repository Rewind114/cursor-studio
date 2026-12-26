"""Smoke-test the installed CLI in a disposable directory outside the checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


def check(cli: Path, work: Path) -> None:
    env = {**os.environ, "PYTHONUTF8": "1", "CURSOR_STUDIO_PROVIDER": "manual",
           "CURSOR_STUDIO_STATE_DIR": str(work / "state")}
    env.pop("PYTHONPATH", None)
    env.pop("CURSOR_STUDIO_HOME", None)

    def run(*args, expected=0):
        proc = subprocess.run(
            [str(cli), "--projects-dir", "projects", "--json", *args],
            cwd=work, capture_output=True, text=True, encoding="utf-8", env=env, timeout=90,
        )
        if proc.returncode != expected:
            raise RuntimeError(f"{args} returned {proc.returncode}: {proc.stderr}")
        return proc.stderr if expected else proc.stdout

    assert "quick-next" in run("--help")
    assert "manual" in run("providers")
    name = "ci_wheel_demo"
    result = json.loads(run("demo", "--name", name))
    assert result["awaiting_approval"] == "planned"
    assert "STAGE ERROR" in run("quick-next", name, expected=3)
    status = json.loads(run("status", name))
    assert status["manifest"]["stage"] == "init" and not any(status["valid_gates"].values())
    assert not any((work / "projects" / name / "dist").iterdir())
    cards = json.loads(run("prompts", name))
    assert cards["pilot"]["prompt_zh"] and cards["pilot"]["prompt_en"]
    with zipfile.ZipFile(json.loads(run("task-pack", name))["absolute_path"]) as pack:
        assert pack.testzip() is None and "references/source_ref.png" in pack.namelist()
    print("Installed CLI, demo, resources, bilingual prompts, task pack and approval boundary passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="cursor-wheel-") as root:
        check(Path(sys.argv[1]).resolve(), Path(root))
