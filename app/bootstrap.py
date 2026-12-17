"""One-time setup and start for Unlimited-SVG. Used by the platform launchers.

Creates a private virtual environment in app/.venv, installs the pinned
requirements (only again when requirements.txt changes), then starts the app.
Standard library only, so any Python 3.9+ can run it.
"""

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VENV_DIR = APP_DIR / ".venv"
REQUIREMENTS = APP_DIR / "requirements.txt"
STAMP = VENV_DIR / "requirements.sha256"


def venv_python():
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def ensure_environment():
    if not venv_python().exists():
        print("Creating the Python environment (one time)...", flush=True)
        venv.create(VENV_DIR, with_pip=True)


def ensure_requirements():
    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if STAMP.exists() and STAMP.read_text().strip() == digest:
        return
    print("Installing dependencies. The first run downloads several GB and can take a while.", flush=True)
    python = str(venv_python())
    subprocess.run([python, "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([python, "-m", "pip", "install", "-r", str(REQUIREMENTS)], check=True)
    STAMP.write_text(digest)


def main():
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is required (3.12 is recommended). Found " + sys.version.split()[0])
    if sys.version_info >= (3, 13):
        print("Note: Python 3.12 is the tested version. Your Python is " + sys.version.split()[0] + ".")
    try:
        ensure_environment()
        ensure_requirements()
    except subprocess.CalledProcessError as error:
        sys.exit(f"Dependency installation failed (exit code {error.returncode}). Check your internet connection and try again.")
    app = APP_DIR / "unlimited_svg_app.py"
    return subprocess.call([str(venv_python()), str(app), *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
