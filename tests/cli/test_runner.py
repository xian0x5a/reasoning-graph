import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / "skills" / "reasoning-graph"
RUNNER_SCRIPT = SKILL_DIR / "scripts" / "run.py"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "valid" / "reasoning-graph-strict-good.json"
SUBPROCESS_TIMEOUT_S = 60

SAMPLE_PATCH = {
    "nodes": [{"id": "O2", "type": "observation", "text": "Second symptom report", "prior": 0.95}],
    "edges": [{"from": "O2", "to": "A1", "type": "supports", "likelihood_ratio": 2}],
}


def clean_caller_env() -> dict[str, str]:
    """Strip outer dev `uv run` and Python bytecode settings so the runner guards its own."""
    env = dict(os.environ)
    for var in (
        "VIRTUAL_ENV",
        "UV_RUN_RECURSION_DEPTH",
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONPYCACHEPREFIX",
    ):
        env.pop(var, None)
    repo_venv = str((REPO_ROOT / ".venv").resolve())
    if "PATH" in env:
        env["PATH"] = os.pathsep.join(
            entry for entry in env["PATH"].split(os.pathsep) if not entry.startswith(repo_venv)
        )
    return env


def run_via_runner(
    script_path: Path,
    *args: str,
    cwd: Path,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", str(script_path), *args],
        cwd=cwd,
        env=clean_caller_env(),
        input=input_text,
        text=True,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT_S,
    )


def snapshot_tree(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*")}


def copy_skill(dest: Path) -> Path:
    skill_copy = dest / "reasoning-graph"
    shutil.copytree(
        SKILL_DIR,
        skill_copy,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )
    return skill_copy


class SkillRunnerTests(unittest.TestCase):
    def test_runner_leaves_skill_dir_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            skill_copy = copy_skill(tmp_path)
            before = snapshot_tree(skill_copy)

            result = run_via_runner(skill_copy / "scripts" / "run.py", "audit", str(FIXTURE), cwd=tmp_path)

            self.assertEqual(result.returncode, 0, result.stderr)
            after = snapshot_tree(skill_copy)
            self.assertEqual(after, before, f"unexpected files written in skill dir: {sorted(after - before)}")

    def test_runner_works_from_hostile_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as skill_tmp, tempfile.TemporaryDirectory() as cwd_tmp:
            skill_copy = copy_skill(Path(skill_tmp))
            hostile_cwd = Path(cwd_tmp)
            (hostile_cwd / ".python-version").write_text("3.9\n", encoding="utf-8")
            (hostile_cwd / "pyproject.toml").write_text("[project\nname = broken\n", encoding="utf-8")

            result = run_via_runner(
                skill_copy / "scripts" / "run.py",
                "init",
                "--goal",
                "Hostile cwd check",
                cwd=hostile_cwd,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            state = json.loads(result.stdout)
            self.assertEqual(state["nodes"], [{"id": "G1", "type": "goal", "text": "Hostile cwd check"}])

    def test_runner_forwards_args_stdin_stdout_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            state_path = tmp_path / "state.json"
            state_path.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

            ok = run_via_runner(
                RUNNER_SCRIPT,
                "record",
                str(state_path),
                "--patch",
                "-",
                "-o",
                "-",
                cwd=tmp_path,
                input_text=json.dumps(SAMPLE_PATCH),
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)
            recorded = json.loads(ok.stdout)
            self.assertIn("O2", {node["id"] for node in recorded["nodes"]})

            failed = run_via_runner(RUNNER_SCRIPT, "init", "--goal", "", cwd=tmp_path)
            self.assertNotEqual(failed.returncode, 0, failed.stdout)
            self.assertIn("--goal", failed.stderr)


if __name__ == "__main__":
    unittest.main()
