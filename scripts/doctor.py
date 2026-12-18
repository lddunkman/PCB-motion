"""Offline diagnostic checks for the local PCB Motion toolchain."""

import argparse
import importlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def runtime():
    base = Path(os.getenv("LOCALAPPDATA", Path.home() / ".cache"))
    return (
        Path(os.getenv("PCB_MOTION_RUNTIME") or base / "pcb-motion" / "runtime-0.1.0")
        .expanduser()
        .resolve()
    )


def check_runtime(root=None):
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise RuntimeError(
            "3D requires a Windows x64 host. Use --mode 2d on this platform."
        )
    root = root or runtime()
    modules = root / "node_modules"
    versions = {
        "node-win-x64": "22.24.0",
        "silk-reel": "0.1.0",
        "occt-import-js": "0.0.23",
        "@remotion/renderer": "4.0.541",
    }
    for lib, version in versions.items():
        package = modules / lib / "package.json"
        if (
            not package.is_file()
            or json.loads(package.read_text(encoding="utf-8")).get("version") != version
        ):
            raise RuntimeError(
                f"Expected {lib}@{version} in {root}. Run tools/install_runtime.py with a fresh PCB_MOTION_RUNTIME."
            )
    for item in [
        modules / "node-win-x64/bin/node.exe",
        modules / "silk-reel/dist/cli.mjs",
        modules / "silk-reel/bundle/bundle.js",
        root / "director-build/node_modules/@esbuild/win32-x64/esbuild.exe",
    ]:
        if not item.is_file():
            raise RuntimeError("Incomplete 3D runtime. Missing " + str(item))
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--3d", dest="three", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    errors = []
    print("Python", sys.version.split()[0], platform.system(), platform.machine())
    if sys.version_info < (3, 10):
        errors.append("Use Python 3.10+")
    for lib in ("numpy", "cv2", "PIL"):
        try:
            print(lib, importlib.import_module(lib).__version__)
        except (ImportError, OSError) as exc:
            errors.append(str(exc) + " | pip install -r requirements.txt")
    if not shutil.which("ffmpeg"):
        errors.append("Add ffmpeg to PATH")
    else:
        print("ffmpeg", shutil.which("ffmpeg"))
        for flag, needs in [
            ("-encoders", ["libx264"]),
            ("-filters", ["xfade", "tpad", "overlay"]),
        ]:
            result = subprocess.run(
                ["ffmpeg", "-hide_banner", flag],
                capture_output=True,
                encoding="utf-8",
                errors="replace",
            )
            for name in needs:
                if name not in result.stdout.split():
                    errors.append("FFmpeg missing " + name)
    if shutil.which("ffprobe"):
        print("ffprobe", shutil.which("ffprobe"))
    elif importlib.util.find_spec("av"):
        print("Using PyAV for stream checks")
    else:
        errors.append("Add ffprobe to PATH or install av")
    if args.three:
        try:
            print("3D runtime", check_runtime())
        except (RuntimeError, ValueError, OSError) as exc:
            errors.append(str(exc))
    if args.live:
        cli = shutil.which("lceda-pro") or shutil.which("easyeda-pro")
        if cli:
            print("EasyEDA CLI", cli)
        else:
            errors.append("Add lceda-pro or easyeda-pro to PATH for live capture")
    if errors:
        sys.exit("\n".join("ERROR " + e for e in errors))
    print("OK. Offline checks passed. Browser/GPU rendering requires a separate test.")


if __name__ == "__main__":
    main()
