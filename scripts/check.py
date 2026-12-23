"""The project's check: python3 scripts/check.py

Runs its parts at the same time, prints what each one said as it finishes, and fails if any of them fails.
"""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = {
    "ruff": ["uvx", "ruff@0.17.8", "check", "--select", "E9,F63,F7,F82", "."],
    "pytest": ["venv/bin/python", "-W", "ignore", "-m", "pytest", "-q", "-n", "4", "--dist", "worksteal"],
    # Without slicing: `-m slicing` does that
    "case": ["cad/.venv/bin/python", "-m", "pytest", "-c", "cad/pyproject.toml", "-q", "-n", "2", "--dist", "worksteal", "cad/tests"],
    "firmware tests": ["pio", "test", "-d", "firmware", "-e", "native"],
    # In a build folder of its own, because PlatformIO empties the whole folder when the project's settings change.
    "T4 firmware": ["env", f"PLATFORMIO_BUILD_DIR={ROOT}/firmware/.pio/build-for-check", "pio", "run", "-d", "firmware", "-e", "t4"],
}


def run(command):
    started = time.monotonic()
    try:
        done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        code, output = done.returncode, done.stdout
    except OSError as error:  # it isn't installed
        code, output = 1, f"{error}\n"
    return code, output, time.monotonic() - started


def main(parts):
    failed = []
    with ThreadPoolExecutor(len(parts)) as pool:
        running = {pool.submit(run, command): name for name, command in parts.items()}
        for part in as_completed(running):
            code, output, seconds = part.result()
            if code:
                failed.append(running[part])
            print(f"== {running[part]}: {'FAILED' if code else 'passed'} in {seconds:.0f} s\n{output.rstrip()}\n", flush=True)
    print(f"FAILED: {', '.join(failed)}" if failed else "All passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(PARTS))
