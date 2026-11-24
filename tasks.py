"""Cross-platform task runner (Windows-friendly; no `make` needed).

Usage: python tasks.py <setup|test|lint|format|ci|report>
"""
from __future__ import annotations

import subprocess
import sys

COMMANDS = {
    "setup": [[sys.executable, "-m", "pip", "install", "-e", ".[dev]"]],
    "test": [[sys.executable, "-m", "pytest", "-q"]],
    "lint": [[sys.executable, "-m", "ruff", "check", "src", "tests", "tasks.py"]],
    "format": [[sys.executable, "-m", "ruff", "format", "src", "tests", "tasks.py"]],
    "report": [[sys.executable, "-m", "jobskill.cli", "report"]],
}
COMMANDS["ci"] = COMMANDS["lint"] + COMMANDS["test"]


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        return 2
    for cmd in COMMANDS[sys.argv[1]]:
        print("+", " ".join(cmd))
        rc = subprocess.call(cmd)
        if rc:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
