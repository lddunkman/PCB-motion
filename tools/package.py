"""Build two reproducible ZIPs. Only exact, reviewed relative paths can be included."""

from argparse import ArgumentParser
import hashlib
from pathlib import Path, PurePosixPath
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOTS = ("scripts/", "agents/", "references/", "examples/", "runtime/")
SKILL_FILES = {
    "SKILL.md",
    "assets/astra.png",
    "NOTICE",
    "THIRD_PARTY_NOTICES.md",
    "LICENSE",
    "requirements.txt",
    "tools/install_runtime.py",
}
ASSETS = {
    "assets/astra.png",
    "examples/demo.epro",
    "examples/demo.step",
    "docs/orbit.jpg",
    "docs/orbit.mp4",
    "docs/routing.gif",
    "docs/assembly.gif",
    "docs/flip.gif",
}


def allowed(root=ROOT):
    manifest = root / "tools/release-files.txt"
    names = manifest.read_text(encoding="utf-8").splitlines()
    if (
        names != sorted(set(names))
        or not SKILL_FILES.issubset(names)
        or not ASSETS.issubset(names)
    ):
        raise ValueError(
            "Missing files or duplicate/unsorted entries in release manifest"
        )
    for name in names:
        rel = PurePosixPath(name)
        invalid = (".git", "work", "outputs", "node_modules", "__pycache__")
        if (
            not name
            or ":" in name
            or "\\" in name
            or rel.is_absolute()
            or ".." in rel.parts
            or rel.as_posix() != name
            or set(rel.parts).intersection(invalid)
        ):
            raise ValueError("Unsafe release path " + name)
        source = root / rel
        if not source.is_file() or source.resolve() != source:
            raise ValueError("Missing file or symbolic link: " + name)
        if name not in ASSETS:
            if source.suffix.lower() not in (
                "",
                ".md",
                ".py",
                ".ts",
                ".txt",
                ".mjs",
                ".cjs",
                ".yaml",
                ".yml",
                ".license",
                ".json",
                ".sha256",
            ) or source.name.startswith(".env"):
                raise ValueError("Unexpected file type " + name)
            source.read_text(encoding="utf-8")
    sums = (root / "tools/demo.sha256").read_text(encoding="utf-8").splitlines()
    expected = [
        hashlib.sha256((root / name).read_bytes()).hexdigest() + "  " + name
        for name in sorted(ASSETS)
    ]
    if sums != expected:
        raise ValueError(
            "Demo assets have changed. Check origin and update tools/demo.sha256 after review."
        )
    return names


def build(dest, root=ROOT):
    names = allowed(root)
    dest.mkdir(exist_ok=True, parents=True)
    records = []
    for kind in ("github", "skill"):
        target = dest / f"pcb-motion-{kind}.zip"
        with zipfile.ZipFile(target, "x") as archive:
            for name in names:
                if (
                    kind == "skill"
                    and name not in SKILL_FILES
                    and not name.startswith(SKILL_ROOTS)
                ):
                    continue
                info = zipfile.ZipInfo("pcb-motion/" + name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(
                    info,
                    (root / name).read_bytes(),
                    compress_type=zipfile.ZIP_DEFLATED,
                    compresslevel=9,
                )
        with zipfile.ZipFile(target) as archive:
            if archive.testzip() is not None:
                raise ValueError("Archive CRC failure")
            print(target, len(archive.namelist()), "files")
        records.append(
            hashlib.sha256(target.read_bytes()).hexdigest() + "  " + target.name
        )
    with (dest / "pcb-motion-SHA256SUMS.txt").open(
        "x", encoding="utf-8", newline="\n"
    ) as f:
        f.write("\n".join(records) + "\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    build(parser.parse_args().out)
