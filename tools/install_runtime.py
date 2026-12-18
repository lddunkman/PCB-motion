"""Install the pinned Windows renderer outside the skill, using npm lockfiles."""

from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from doctor import runtime, check_runtime


def main():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        sys.exit("3D requires Windows x64. No npm dependencies needed for 2D.")
    dest = runtime()
    if dest.exists():
        try:
            check_runtime(dest)
        except (RuntimeError, OSError, ValueError) as exc:
            sys.exit(
                f"{exc}\nExisting directory left untouched. Set PCB_MOTION_RUNTIME to a new path."
            )
        print("Already installed:", dest)
        return
    npm = shutil.which("npm.cmd")
    if not npm:
        sys.exit("Install Node.js with npm first, then reopen the terminal.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pcb-install-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "runtime"
        for part in (".", "director-build"):
            folder = stage / part
            folder.mkdir()
            for filename in ("package.json", "package-lock.json"):
                shutil.copyfile(ROOT / "runtime" / part / filename, folder / filename)
            subprocess.run(
                [
                    npm,
                    "ci",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--include=optional",
                ],
                cwd=folder,
                check=True,
            )
        check_runtime(stage)
        if dest.exists():
            raise FileExistsError(dest)
        stage.rename(dest)
    print("Installed:", dest)


if __name__ == "__main__":
    main()
