"""Build the one-click download packages into dist/.

Each package contains the local app, the pinned requirements, the shared
INSTALL.txt, the LICENSE, and only the launcher for its platform.

    python scripts/build_release.py
"""

import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NAME = "Unlimited-SVG"
APP_FILES = ["unlimited_svg_app.py", "bootstrap.py", "requirements.txt"]
PLATFORMS = {
    "windows": ("start-windows.bat", "zip"),
    "macos": ("start-macos.command", "zip"),
    "linux": ("start-linux.sh", "tar.gz"),
}
EXECUTABLE = {"start-macos.command", "start-linux.sh"}


def collect(platform):
    launcher, _ = PLATFORMS[platform]
    entries = []  # (archive path, source path, is_executable)
    for name in APP_FILES:
        entries.append((f"{NAME}/app/{name}", ROOT / "app" / name, False))
    entries.append((f"{NAME}/{launcher}", ROOT / "packaging" / launcher, launcher in EXECUTABLE))
    entries.append((f"{NAME}/INSTALL.txt", ROOT / "packaging" / "INSTALL.txt", False))
    entries.append((f"{NAME}/LICENSE", ROOT / "LICENSE", False))
    for archive_path, source, _ in entries:
        if not source.exists():
            raise FileNotFoundError(source)
    return entries


def build(platform):
    entries = collect(platform)
    _, kind = PLATFORMS[platform]
    if kind == "zip":
        output = DIST / f"{NAME}-{platform}.zip"
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for archive_path, source, executable in entries:
                info = zipfile.ZipInfo(archive_path)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = ((0o755 if executable else 0o644) & 0xFFFF) << 16
                archive.writestr(info, source.read_bytes())
    else:
        output = DIST / f"{NAME}-{platform}.tar.gz"
        modes = {archive_path: (0o755 if executable else 0o644) for archive_path, _, executable in entries}
        with tarfile.open(output, "w:gz") as archive:
            for archive_path, source, _ in entries:
                def set_mode(member, path=archive_path):
                    member.mode = modes[path]
                    return member
                archive.add(source, arcname=archive_path, filter=set_mode)
    return output


def main():
    DIST.mkdir(exist_ok=True)
    for platform in PLATFORMS:
        print(build(platform))


if __name__ == "__main__":
    main()
