"""Build the local Silk Reel fork from TypeScript and render using the pinned WebGL bundle."""

from pathlib import Path
import os, subprocess, json, shutil, argparse

here = Path(__file__).resolve().parent
rt = Path(
    os.getenv("PCB_MOTION_RUNTIME")
    or Path(os.environ["LOCALAPPDATA"]) / "pcb-motion/runtime-0.1.0"
).expanduser().resolve()
pkg = rt / "node_modules/silk-reel"
node = rt / "node_modules/node-win-x64/bin/node.exe"
parser = argparse.ArgumentParser()
parser.add_argument("out", type=Path)
parser.add_argument("--board", type=Path, required=True)
parser.add_argument("--plan", type=Path, default=here / "core-fast.json")
parser.add_argument("--hero", required=True)
parser.add_argument("--inspect", action="store_true")
parser.add_argument("--final", action="store_true")
parser.add_argument(
    "--lighting",
    choices=["graphite", "pearl", "original"],
    default="graphite",
    help="Core 3D lighting, independent of the solder sweep",
)
parser.add_argument("--placements", type=Path)
parser.add_argument("--turn", type=Path)
parser.add_argument("--wide", action="store_true")
parser.add_argument("--tin", action="store_true")
parser.add_argument("--start-frame", type=int, default=0)
args = parser.parse_args()
out = args.out.resolve()
if out.suffix.lower() != ".mp4" or out.exists() or out.with_suffix(".json").exists():
    raise ValueError("Choose a new MP4 name")
if json.loads((pkg / "package.json").read_text())["version"] != "0.1.0":
    raise ValueError("Expected silk-reel 0.1.0")
out.parent.mkdir(parents=True, exist_ok=True)
import tempfile, atexit

dest = Path(tempfile.mkdtemp(prefix="director-", dir=rt))
atexit.register(shutil.rmtree, dest, ignore_errors=True)
(dest / "dist").mkdir(parents=True, exist_ok=True)
for d in ["bundle", "assets", "licenses"]:
    if not (dest / d).exists():
        shutil.copytree(pkg / d, dest / d)
shutil.copy(pkg / "LICENSE", dest)
if args.tin:
    from tin import build_tin

    plan = json.loads(args.plan.read_text())
    build_tin(
        pkg / "bundle/bundle.js",
        dest / "bundle/bundle.js",
        plan.get("coreFirst", False),
        plan["beats"] + plan.get("introExtra", 0),
    )
if args.lighting != "original":
    from studio import relight

    bundle = dest / "bundle/bundle.js"
    display = False
    if args.board.name.endswith(".pcb.json"):
        fp = next(
            f
            for f in json.loads(args.board.read_text("utf8"))["footprints"]
            if f["ref"] == args.hero
        )
        display = any(
            tag in str(fp.get("footprint", "")).upper() for tag in ("OLED", "SSD13")
        )
    bundle.write_text(
        relight(bundle.read_text(encoding="utf8"), args.lighting, display),
        encoding="utf8",
    )
if args.turn:
    from flip import turn_bundle

    bundle = dest / "bundle/bundle.js"
    bundle.write_text(turn_bundle(bundle.read_text("utf8")), encoding="utf8")
print("Core lighting:", args.lighting, flush=True)
cli = dest / "dist/shot.mjs"
compiler = rt / "director-build/node_modules/@esbuild/win32-x64/esbuild.exe"
aliases = [
    "--alias:@silk-reel/" + p + "=./silkreel/" + p + "/src/index.ts"
    for p in ("ingest", "choreo")
]
subprocess.run(
    [
        compiler,
        "main.mjs",
        "--bundle",
        "--platform=node",
        "--format=esm",
        "--packages=external",
        "--alias:@remotion/bundler=./silkreel/cli/src/npx/no-bundler.ts",
        *aliases,
        "--alias:@silk-reel/render-api=./silkreel/cli/src/npx/render-api.ts",
        "--outfile=" + str(cli),
    ],
    cwd=here,
    check=True,
)
env = dict(
    os.environ, D_PLAN=str(args.plan.resolve()), D_SCAN="1" if args.inspect else ""
)
env["D_REFS"] = str(args.placements.resolve()) if args.placements else ""
env["D_TURN"] = str(args.turn.resolve()) if args.turn else ""
env["D_WIDE"] = "1" if args.wide else ""
env["PATH"] = str(node.parent) + os.pathsep + env["PATH"]
env["PCB_START_FRAME"] = str(args.start_frame)
subprocess.run(
    [
        node,
        cli,
        args.board.resolve(),
        "--style",
        "trace",
        "--aspect",
        "16:9",
        "--seed",
        "42",
        "--hero",
        args.hero,
        "--no-models",
        "--no-audio",
        "-o",
        out,
    ]
    + ([] if args.final else ["--draft"]),
    env=env,
    cwd=rt,
    check=True,
)
