"""3D renderer for the PCB Motion Skill. Pinned local Node dependency cache."""

from pathlib import Path
import os, subprocess as sp, json, shutil

HERE = Path(__file__).resolve().parent


def render(
    board, out, models=(), title=None, fps=60, hybrid=True, hero=None, bodies=None
):
    runtime = Path(
        os.getenv("PCB_MOTION_RUNTIME")
        or Path(os.getenv("LOCALAPPDATA", Path.home() / ".cache"))
        / "pcb-motion"
        / "runtime-0.1.0"
    ).resolve()
    nm = runtime / "node_modules"
    node = nm / "node-win-x64/bin/node.exe"
    silk = nm / "silk-reel"
    cli = silk / "dist/cli.mjs"
    if not node.exists() or not cli.exists():
        raise SystemExit(
            "Install the local runtime as described in SKILL.md. Expected "
            + str(runtime)
        )
    if json.loads((silk / "package.json").read_text())["version"] != "0.1.0":
        raise SystemExit("Use silk-reel 0.1.0 for this camera adapter")
    board = Path(board).resolve()
    out = Path(out).resolve()
    if out.exists() or out.with_suffix(".poster.png").exists():
        raise SystemExit("3D target occupied")
    env = dict(os.environ, PCB_FPS=str(fps), PCB_HYBRID=str(int(hybrid)))
    env.pop("PCB_BODIES", None)
    env.pop("PCB_RENDER_REPORT", None)
    env["PATH"] = str(node.parent) + os.pathsep + env["PATH"]
    cmd = [
        str(node),
        "--import",
        (HERE / "trace.mjs").as_uri(),
        str(cli),
        str(board),
        "--style",
        "trace",
        "--aspect",
        "16:9",
        "--no-audio",
        "--seed",
        "42",
        "-o",
        str(out),
    ]
    if bodies:
        env["PCB_BODIES"] = str(Path(bodies).resolve())
        env["PCB_RENDER_REPORT"] = str(out.with_suffix(".scene.json"))
        cmd.append("--no-models")
    if title:
        cmd.extend(["--title", title])
    if hero:
        cmd.extend(["--hero", hero])
    for path in models:
        if not Path(path).is_dir():
            raise SystemExit("Unknown STEP directory " + str(path))
        cmd.extend(["--models", str(Path(path).resolve())])
    sp.run(cmd, cwd=runtime, env=env, check=True)


def passive_models(board, library, work, dirs):
    """Stage generic, size-matched chips only for missing EasyEDA files."""
    import re

    if not library.is_dir():
        raise SystemExit("Unknown KiCad 3dmodels library " + str(library))
    dest = Path(work) / "standard-parts"
    sources = set(
        x.name.lower()
        for folder in dirs
        for x in Path(folder).rglob("*")
        if x.is_file()
    )
    filenames = set(
        re.findall(
            r'EASYEDA_MODELS/([RC](?:0402|0603|0805|1206)(?:_[a-zA-Z0-9_.-]+)?[.]step)"',
            board.read_text(encoding="utf-8-sig"),
        )
    )
    for name in sorted(filenames):
        if (board.parent / "EASYEDA_MODELS" / name).exists() or name.lower() in sources:
            continue
        folder = "Resistor_SMD.3dshapes" if name[0] == "R" else "Capacitor_SMD.3dshapes"
        model = next(
            (library / folder).glob(f"{name[0]}_{name[1:5]}_*Metric.step"), None
        )
        if model:
            dest.mkdir(exist_ok=True)
            shutil.copyfile(model, dest / name)
            print("Generic package", model.name, "for", name, flush=True)
    return [dest] if dest.is_dir() else []
