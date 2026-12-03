"""PostToolUse hook: ruff-check the Python file Claude just edited.

Exit 2 with findings on stderr feeds them back to Claude so it fixes them.
Never blocks for tooling problems: no-op for non-Python files, when ruff is
unavailable, or when ruff itself errors (bad config, crash).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path


def ruff_commands() -> list[list[str]]:
    root = Path(__file__).resolve().parents[2]
    cmds = []
    for candidate in (root / ".venv" / "Scripts" / "ruff.exe", root / ".venv" / "bin" / "ruff"):
        if candidate.exists():
            cmds.append([str(candidate)])
    if exe := shutil.which("ruff"):
        cmds.append([exe])
    cmds.append([sys.executable, "-m", "ruff"])
    return cmds


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    path = (data.get("tool_input") or {}).get("file_path") or ""
    if not path.endswith(".py") or not Path(path).exists():
        return 0
    root = Path(__file__).resolve().parents[2]
    if not Path(path).resolve().is_relative_to(root):  # only lint project files
        return 0
    for cmd in ruff_commands():
        try:
            result = subprocess.run(
                [*cmd, "check", "--output-format", "concise", path],
                capture_output=True, text=True, timeout=50,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return 0
        if result.returncode == 1 and result.stdout.strip():  # 1 = lint violations
            print(f"ruff found issues in {path} (fix them):\n{result.stdout.strip()}", file=sys.stderr)
            return 2
        # Any other code: ruff missing ("No module named ruff") or config error → try next / skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
