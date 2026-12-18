"""PCB Motion entry point. The default video pairs EDA with a 3D trace film."""

from pathlib import Path
import argparse, json, subprocess as sp, sys, tempfile, math, shutil, zipfile
from plans import validate
from doctor import check_runtime
from reel import render, passive_models
from style import end_card
from timing import LIMIT, budget, fit_plan

HERE = Path(__file__).resolve().parent


def audio_duration(path):
    if not path.is_file():
        raise ValueError("Expected an audio file")
    if shutil.which("ffprobe"):
        data = json.loads(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "a:0",
                    "-show_entries",
                    "stream=duration:format=duration",
                    "-of",
                    "json",
                    str(path),
                ]
            )
        )
        if not data.get("streams"):
            raise ValueError("No audio stream in " + str(path))
        for info in (data["streams"][0], data.get("format", {})):
            if info.get("duration") not in (None, "N/A"):
                return float(info["duration"])
    else:
        import av

        with av.open(str(path)) as media:
            if not media.streams.audio:
                raise ValueError("No audio stream in " + str(path))
            stream = media.streams.audio[0]
            if stream.duration is not None:
                return float(stream.duration * stream.time_base)
            if media.duration is not None:
                return media.duration / av.time_base
    raise ValueError("Cannot measure audio. Convert to WAV and retry.")


def probe(path):
    if not shutil.which("ffprobe"):
        import av

        with av.open(str(path)) as stream:
            v = stream.streams.video[0]
            rate = v.average_rate
            item = dict(
                width=v.width,
                height=v.height,
                r_frame_rate=f"{rate.numerator}/{rate.denominator}",
                duration=float(v.duration * v.time_base),
                nb_frames=v.frames,
            )
            a = next(iter(stream.streams.audio), None)
            return item, (dict(duration=float(a.duration * a.time_base)) if a else None)
    p = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,width,height,r_frame_rate,duration,nb_frames",
                "-of",
                "json",
                str(path),
            ]
        )
    )
    v = next(t for t in p["streams"] if t["codec_type"] == "video")
    audio = next((t for t in p["streams"] if t["codec_type"] == "audio"), None)
    return v, audio


def finish(
    eda,
    trace,
    out,
    work,
    fps,
    audio=None,
    mute=False,
    card=None,
    card_sec=2.5,
    audio_start=0.0,
    flow=False,
    copper_hold=False,
    stack=None,
    second=None,
    shots=None,
    turn=None,
):
    paths = [p for p in [eda, trace] if p]
    v = [probe(p)[0] for p in paths]
    for item in v:
        if (item["width"], item["height"]) != (1920, 1080) or item[
            "r_frame_rate"
        ] != f"{fps}/1":
            raise ValueError("Expected matched 1080p source FPS: " + str(item))
    counts = [int(item["nb_frames"]) for item in v]
    if second and not trace:
        raise ValueError("Second side requires first side")
    eda_n, overlap, total = budget(
        fps,
        counts[0] if eda else 0,
        counts[-1] if trace else 0,
        bool(second),
        round(card_sec * fps) if card else 0,
        flow,
        copper_hold,
    )
    dur = [n / fps for n in counts]
    cross = overlap / fps
    layout_filter = ""
    if eda and eda_n != counts[0]:
        # Also cap cached layout clips. Preserve the complete registered overhead hold.
        hold = overlap if flow else 0
        src_n = counts[0] - hold
        dst_n = eda_n - hold
        layout_filter = (
            f"settb=AVTB,setpts=(PTS-STARTPTS)*{dst_n}/{src_n},fps={fps},"
            f"tpad=stop={hold + 2}:stop_mode=clone,trim=end_frame={eda_n},setpts=PTS-STARTPTS,"
        )
        dur[0] = eda_n / fps
        print("Retiming cached layout:", counts[0], "to", eda_n, "frames", flush=True)
    transition = "fade"
    if flow and len(paths) == 2:
        transition = "custom:expr='A+(B-A)*(0.5-0.5*cos(PI*clip((1-P-0.58*(0.89*X/W+0.11*Y/H))/0.42,0,1)))'"
    # Use the first registered overhead frame for the wipe, then play the full light pass.
    preroll = round(cross * fps) if copper_hold and flow else 0
    if stack:
        if len(paths) != 2:
            raise ValueError("Layer sequence needs a 2D and 3D segment")
        sv = probe(stack)[0]
        if (sv["width"], sv["height"], sv["r_frame_rate"]) != (1920, 1080, f"{fps}/1"):
            raise ValueError("Layer segment format mismatch")
        if not flow or not copper_hold:
            raise ValueError("Layer sequence needs the long copper transition")
        beat = 60 / 130
        nf = lambda beats: round(beats * beat * fps)
        count = int(v[1]["nb_frames"])
        if abs(count - nf(30)) > 1 or int(sv["nb_frames"]) != nf(4):
            raise ValueError(
                "Use the 30-beat core-flow scene and the matching 4-beat copper clip"
            )
        # Original 4/6/14/6 becomes 4 (copper), 4 (layers), 4/12/6. Keep the final sweep intact.
        cut = nf(4)
        fade = max(2, round(beat * fps * 0.30))
        src = [cut, nf(10), nf(24), count]
        dst = [2 * cut, nf(12), nf(24), count]
        length = dur[0] + count / fps
    else:
        length = sum(dur) - cross + preroll / fps
    if card and not 0.6 <= card_sec <= 30:
        raise ValueError("End card must last 0.6 to 30 seconds")
    if audio_start < 0 or (audio_start and not audio):
        raise ValueError("Use --audio-start with --audio and a nonnegative offset")
    if card:
        frames = round(card_sec * fps)
        length += frames / fps
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-n"]
    for p in paths:
        cmd += ["-i", str(p)]
    if stack:
        cmd += ["-i", str(stack)]
    filters = []
    if stack:
        stack_start = dur[0] + cut / fps
        join = dur[0] + (2 * cut - fade) / fps
        filters += [
            "[0:v]"
            + layout_filter
            + "settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[a]",
            "[1:v]split=4[b0][b1][b2][b3]",
            f"[b0]trim=end_frame={cut},tpad=start={preroll}:start_mode=clone:stop={fade}:stop_mode=clone,settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[b]",
            "[2:v]settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[c]",
        ]
        for j in range(3):
            n = dst[j + 1] - dst[j]
            m = src[j + 1] - src[j]
            filters.append(
                f"[b{j + 1}]trim=start_frame={src[j]}:end_frame={src[j + 1]},settb=AVTB,setpts=(PTS-STARTPTS)*{n}/{m},fps={fps},tpad=stop=2:stop_mode=clone,trim=end_frame={n},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[r{j}]"
            )
        filters += [
            f"[r0][r1][r2]concat=n=3:v=1:a=0,fps={fps},tpad=start={fade}:start_mode=clone,settb=AVTB,setpts=PTS-STARTPTS[tail]",
            f"[a][b]xfade=transition={transition}:duration={cross}:offset={dur[0] - cross}[ab]",
            f"[ab][c]xfade=transition=fade:duration={fade / fps}:offset={stack_start}[abc]",
            f"[abc][tail]xfade=transition=fade:duration={fade / fps}:offset={join}[v]",
        ]
        video = [
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]
    elif len(paths) == 2:
        pad = f"tpad=start={preroll}:start_mode=clone," if preroll else ""
        filters += [
            "[0:v]"
            + layout_filter
            + "settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[a]",
            f"[1:v]{pad}settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[b]",
            f"[a][b]xfade=transition={transition}:duration={cross}:offset={dur[0] - cross}[v]",
        ]
        video = [
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]
        print(
            f"2D to 3D at {dur[0] - cross:.3f}s, overhead blend {cross:.3f}s",
            flush=True,
        )
    else:
        video = ["-map", "0:v", "-c:v", "copy"]
    idx = len(paths) + int(bool(stack))
    a = "[v]" if len(paths) == 2 else "[0:v]"
    if layout_filter and len(paths) == 1:
        filters.append("[0:v]" + layout_filter + "format=yuv420p[layout]")
        a = "[layout]"
        video = [
            "-map",
            a,
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]
    if second:
        from sides import join

        sv = probe(second)[0]
        if (sv["width"], sv["height"], sv["r_frame_rate"], int(sv["nb_frames"])) != (
            1920,
            1080,
            f"{fps}/1",
            round(25 * 60 / 130 * fps),
        ):
            raise ValueError("Expected core-fast opposite side at matching frame rate")
        turn = turn or Path(work) / "turn.mp4"
        tv = probe(turn)[0]
        if (tv["width"], tv["height"], tv["r_frame_rate"], int(tv["nb_frames"])) != (
            1920,
            1080,
            f"{fps}/1",
            round(4 * 60 / 130 * fps),
        ):
            raise ValueError("Expected native 4-beat board turn at matching frame rate")
        span = dur[-1] - (8 if stack or flow else 3) * 60 / 130
        a, added = join(
            cmd,
            filters,
            work,
            idx,
            a,
            length - (frames / fps if card else 0),
            fps,
            second,
            shots,
            span,
            turn,
        )
        idx += 4
        length += added
        video = [
            "-map",
            a,
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]
    if card:
        cmd += ["-loop", "1", "-framerate", str(fps), "-i", str(card)]
        filters += [
            a + "setsar=1,format=yuv420p[main]",
            f"[{idx}:v]trim=end_frame={frames},scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,fade=in:s={round(0.08 * fps)}:n={round(0.16 * fps)},fade=out:s={frames - round(0.3 * fps)}:n={round(0.28 * fps)}[end]",
            f"[main][end]concat=n=2:v=1:a=0,fps={fps}[final]",
        ]
        video = [
            "-map",
            "[final]",
            "-c:v",
            "libx264",
            "-crf",
            "15",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
        ]
    if round(length * fps) != total or total > LIMIT * fps:
        raise ValueError("Assembly timing mismatch")
    length = total / fps
    ai = idx + int(bool(card))
    # Map only the explicitly supplied track. Cached scenes may contain old audio.
    mute = mute or audio is None
    sound = ["-an"]
    if not mute:
        cmd += ["-stream_loop", "-1", "-ss", str(audio_start), "-i", str(audio)]
        filters.append(
            f"[{ai}:a:0]aresample=48000,volume=-3.1dB,afade=t=in:d=0.06,afade=t=out:st={length - 0.65}:d=0.65[mix]"
        )
        sound = ["-map", "[mix]", "-c:a", "aac", "-b:a", "192k"]
    if filters:
        cmd += ["-filter_complex", ";".join(filters)]
    cmd += (
        video
        + sound
        + ["-t", str(round(length, 6)), "-movflags", "+faststart", str(out)]
    )
    sp.run(cmd, check=True)
    info, snd = probe(out)
    if (
        int(info["nb_frames"]) > LIMIT * fps
        or float(info["duration"]) > LIMIT
        or (snd and float(snd["duration"]) > LIMIT)
    ):
        raise ValueError("Output exceeds the 40 second limit")
    if (
        abs(float(info["duration"]) - length) > 0.05
        or (snd is None) != mute
        or (snd and abs(float(snd["duration"]) - length) > 0.08)
    ):
        raise ValueError("Check final stream durations: " + str((info, snd)))
    print("Verified", out, info, snd)


def verify_scene(trace, native):
    report = json.loads(Path(str(native) + ".report.json").read_text(encoding="utf8"))
    scene = json.loads(
        Path(trace).with_suffix(".scene.json").read_text(encoding="utf8")
    )
    used = set(scene["usedRefs"])
    sides = {report["stats"][r]["side"] for r in used}
    if len(sides) != 1 or len(used) != len(scene["usedRefs"]):
        raise ValueError("Unexpected scene grouping")
    same = {r for r, data in report["stats"].items() if data["side"] in sides}
    print(
        "Actual scene:",
        len(used),
        "native models,",
        len(same - used),
        "omitted on the visible side,",
        len(report["stats"]) - len(same),
        "on the other side. Estimated:",
        scene["approximate"],
    )
    if same - used:
        print("Inspect these omitted placements:", sorted(same - used))
    return used


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    plans = parser.add_mutually_exclusive_group()
    plans.add_argument("--plan", type=Path)
    plans.add_argument(
        "--auto-plan",
        action="store_true",
        help="Draft a layout plan from routed nets and matching pads",
    )
    parser.add_argument(
        "--write-plan",
        type=Path,
        help="Save an editable automatic plan without rendering",
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fps", type=int, choices=[24, 25, 30, 50, 60], default=60)
    parser.add_argument("--mode", choices=["hybrid", "2d", "3d"], default="hybrid")
    parser.add_argument("--models", type=Path, action="append", default=[])
    parser.add_argument("--passive-library", type=Path)
    parser.add_argument("--title")
    from sides import DEFAULT_BACK_MIN

    parser.add_argument(
        "--back-min",
        type=int,
        default=DEFAULT_BACK_MIN,
        help="Minimum populated B.Cu count for automatic dual-face shots (default %(default)s, 1 for both)",
    )
    parser.add_argument("--hero")
    parser.add_argument(
        "--other-hero", help="Override auto selection on opposite assembly face"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--audio",
        type=Path,
        help="Optional authorized track. No audio stream by default.",
    )
    group.add_argument(
        "--mute", action="store_true", help="Output video only (default)"
    )
    parser.add_argument("--work", type=Path, default=Path("work"))
    parser.add_argument(
        "--audio-start",
        type=float,
        default=0,
        help="Seconds into the explicitly selected track",
    )
    cards = parser.add_mutually_exclusive_group()
    cards.add_argument(
        "--astra",
        action="store_true",
        help="Use the default GPT-6.3 Astra closing card",
    )
    cards.add_argument(
        "--no-end-card", action="store_true", help="End on the assembled board"
    )
    cards.add_argument(
        "--end-card",
        type=Path,
        help="End on this image after showing the complete board",
    )
    parser.add_argument(
        "--card-seconds",
        type=float,
        help="Default 2.15 s for Astra, 2.5 s for a custom image",
    )
    parser.add_argument("--style", choices=["auto", "core", "classic"], default="auto")
    parser.add_argument(
        "--lighting",
        choices=["graphite", "pearl", "original"],
        default="graphite",
        help="Core 3D lighting, independent of the solder sweep",
    )
    parser.add_argument("--no-tin", action="store_true")
    parser.add_argument("--inspect-3d", action="store_true")
    parser.add_argument(
        "--explode-layers",
        action="store_true",
        help="Insert an exploded copper-layer view",
    )
    parser.add_argument(
        "--step", type=Path, help="Matching EasyEDA Outfit STEP for an offline .epro"
    )
    parser.add_argument(
        "--select", help="Explicit .epcb entry in an offline multi-board .epro"
    )
    opts = parser.parse_args()
    if opts.back_min < 1:
        parser.error("--back-min must be a positive integer")
    source = opts.board.resolve(strict=True)
    if not source.is_file():
        parser.error("Expected a PCB file")
    if not (
        source.suffix.lower() in (".epro", ".kicad_pcb")
        or source.name.endswith(".pcb.json")
    ):
        parser.error(
            "Expected .epro, current.pcb.json or .kicad_pcb. For .epro2/.eprj2 use live.py in EasyEDA Pro."
        )
    if opts.write_plan and (opts.plan or opts.auto_plan or opts.out or opts.inspect_3d):
        parser.error("Use --write-plan FILE by itself to create a new editable plan")
    if opts.write_plan and (
        opts.write_plan.suffix.lower() != ".json" or opts.write_plan.exists()
    ):
        parser.error("Choose an unused .json file for --write-plan")
    if opts.inspect_3d and opts.mode == "2d":
        parser.error("--inspect-3d requires 3D mode or hybrid mode")
    if opts.auto_plan and (not opts.out or opts.mode == "3d" or opts.inspect_3d):
        parser.error(
            "Use --auto-plan with a 2D or hybrid output, or --write-plan FILE to save the plan"
        )
    out = opts.out.resolve() if opts.out else None
    preview = bool(
        out
        and out.suffix.lower() in (".jpg", ".png")
        and opts.mode != "3d"
        and not opts.inspect_3d
    )
    if out and not preview and out.suffix.lower() != ".mp4":
        parser.error("Choose an MP4 target or a 2D preview sheet (.jpg/.png)")
    if out and out.exists():
        parser.error("Choose a new --out path")
    rendering = bool(out and not opts.inspect_3d)
    need3d = opts.inspect_3d or (rendering and opts.mode != "2d" and not preview)
    if (opts.step or opts.select) and source.suffix.lower() != ".epro":
        parser.error("--step and --select apply to .epro projects")
    if rendering and opts.mode != "3d" and not (opts.plan or opts.auto_plan):
        parser.error("Specify --plan FILE or --auto-plan for a layout sequence")
    if need3d and source.suffix.lower() == ".epro" and not opts.step:
        parser.error(
            "Native 3D requires --step with a matching Outfit assembly. For 2D use --mode 2d."
        )
    video_output = rendering and not preview
    card, opts.card_seconds = end_card(
        opts.end_card, opts.card_seconds, disabled=opts.no_end_card
    )
    if card and (video_output or opts.end_card):
        from PIL import Image

        with Image.open(card) as im:
            if im.format not in ("PNG", "JPEG"):
                parser.error("Use a PNG or JPEG end card")
            im.verify()
    if (
        not math.isfinite(opts.audio_start)
        or opts.audio_start < 0
        or (opts.audio_start and not opts.audio)
    ):
        parser.error("Invalid audio offset or missing --audio")
    if opts.audio:
        opts.audio = opts.audio.resolve(strict=True)
        if not opts.audio_start < audio_duration(opts.audio):
            parser.error("Audio start is beyond the available track")
    if video_output:
        print(
            "Soundtrack:", "custom" if opts.audio else "none (video only)", flush=True
        )
        print(
            "End card:",
            card.name if card else "off",
            opts.card_seconds,
            "s",
            flush=True,
        )
    if rendering and not preview and not shutil.which("ffmpeg"):
        parser.error("FFmpeg missing. Run scripts/doctor.py")
    layout_plan = {}
    if opts.plan and rendering and opts.mode != "3d":
        layout_plan = validate(json.loads(opts.plan.read_text(encoding="utf-8-sig")))
    if source.suffix.lower() == ".epro":
        from native import prepare

        opts.work.mkdir(parents=True, exist_ok=True)
        step = opts.step if need3d else None
        source = prepare(
            source,
            tempfile.mkdtemp(prefix="easyeda-", dir=opts.work.resolve()),
            step,
            opts.select,
        )
        print("Native scene:", source, flush=True)
    inspect = [sys.executable, "-B", str(HERE / "eda.py"), str(source)]
    if not rendering and not opts.inspect_3d:
        if opts.write_plan:
            inspect += ["--write-plan", str(opts.write_plan.resolve())]
        sp.run(inspect, check=True)
        return
    from live import resolve

    native = (
        resolve(source)
        if need3d
        or (
            preview
            and opts.mode != "2d"
            and (source.parent / "current.motion.json").exists()
        )
        else None
    )
    if need3d and not native and source.name.endswith(".pcb.json"):
        parser.error(
            "Missing verified STEP cache. Supply a matching .epro and --step or use --mode 2d."
        )
    if need3d:
        check_runtime()
    shots = []
    if native and source.name.endswith(".pcb.json") and (opts.inspect_3d or opts.out):
        from sides import plan_sides, read, audit

        shots = plan_sides(
            json.loads(read(source)),
            json.loads(read(source.parent / "native.json"))["parts"],
            json.loads(read(str(native) + ".report.json"))["stats"],
            opts.hero,
            opts.other_hero,
            opts.back_min,
        )
        opts.hero = shots[0]["hero"]
        skipped = shots[0].get("skippedBack", [])
        if skipped:
            print(
                f"B.Cu omitted from film: {len(skipped)} mounted parts below minimum {opts.back_min}. "
                f"No turn or second assembly. References: {skipped}",
                flush=True,
            )
        for shot in shots:
            print(
                "Assembly:",
                shot["face"],
                len(shot["refs"]),
                "hero",
                shot["hero"],
                "missing STEP:",
                shot["missingSTEP"],
                flush=True,
            )
    elif opts.other_hero:
        parser.error("Second hero needs a native EasyEDA assembly")
    back = bool(shots and shots[0]["side"] == 2)
    core = bool(
        native and opts.style != "classic" and opts.hero and opts.fps in (30, 60)
    )
    if (
        source.name.endswith(".pcb.json")
        and (
            opts.inspect_3d
            or (opts.out and opts.out.suffix.lower() == ".mp4" and opts.mode != "2d")
        )
        and not core
    ):
        parser.error(
            "Native 3D needs a matching Outfit STEP and 30/60 fps. For 2D use --mode 2d."
        )
    if (opts.style == "core" or opts.inspect_3d) and need3d and not core:
        parser.error("Core requires a verified native STEP snapshot and 30 or 60 fps")
    if native:
        print("Native STEP enabled:", native, flush=True)
        if opts.models or opts.passive_library:
            parser.error(
                "Native snapshot already supplies the models. Do not mix in library substitutions."
            )
        if not shots and opts.hero and opts.mode == "hybrid":
            placements = json.loads(
                (source.parent / "native.json").read_text(encoding="utf8")
            )["parts"]
            if any(r[0] == opts.hero and r[4] == 2 for r in placements):
                parser.error(
                    "A bottom view mirrors the front layout. Use --mode 3d for a bottom-side hero."
                )
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
    opts.work.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="pcb-", dir=opts.work.resolve()))
    print("Render directory:", directory, flush=True)
    if opts.auto_plan:
        opts.plan = directory / "auto-plan.json"
        sp.run(inspect + ["--write-plan", str(opts.plan)], check=True)
        layout_plan = validate(json.loads(opts.plan.read_text(encoding="utf-8-sig")))
    flow = bool(
        core
        and layout_plan.get("flow")
        and abs(layout_plan.get("hold", 0) - 240 / 130) < 0.01
    )
    if (
        opts.explode_layers
        and not opts.inspect_3d
        and (opts.mode != "hybrid" or not flow or not layout_plan.get("copper_hold"))
    ):
        parser.error("--explode-layers needs hybrid core-flow with copper_hold enabled")
    eda = trace = second = None
    card_n = round(opts.card_seconds * opts.fps) if card else 0
    trace_n = round((30 if flow else 25) * 60 / 130 * opts.fps) if core else 0
    if opts.mode == "3d":
        budget(opts.fps, 0, trace_n, len(shots) == 2, card_n)

    def layout_clip(target, n):
        effective = fit_plan(layout_plan, opts.fps, n, len(shots) == 2, card_n, flow)
        validate(effective, opts.fps, timing=True)
        planfile = directory / "layout-plan.json"
        planfile.write_text(json.dumps(effective, indent=2), encoding="utf8")
        layout = inspect + ["--plan", str(planfile), "--fps", str(opts.fps)]
        if back:
            layout += ["--back-view"]
        sp.run(layout + ["--out", str(target)], check=True)

    if preview:
        layout_clip(out, trace_n)
        return
    if opts.mode != "3d" and not opts.inspect_3d and (core or opts.mode == "2d"):
        eda = directory / "eda.mp4"
        layout_clip(eda, trace_n)
    if opts.mode != "2d":
        trace = directory / "trace.mp4"
        if opts.passive_library:
            opts.models += passive_models(
                source, opts.passive_library, directory, opts.models
            )
        if core:
            if shots:
                mounted = directory / "placements.json"
                mounted.write_text(
                    json.dumps([r for shot in shots for r in shot["refs"]]),
                    encoding="utf8",
                )
            for i, shot in enumerate(shots or [dict(hero=opts.hero)]):
                target = trace if i == 0 else directory / "opposite.mp4"
                cmd = [
                    sys.executable,
                    "-B",
                    str(HERE / "director/run.py"),
                    str(target),
                    "--board",
                    str(source),
                    "--hero",
                    shot["hero"],
                    "--lighting",
                    opts.lighting,
                ]
                if shots:
                    cmd += ["--placements", str(mounted)]
                if not opts.no_tin:
                    cmd.append("--tin")
                if flow and not i:
                    cmd += ["--plan", str(HERE / "director/core-flow.json")]
                if i:
                    second = target
                if len(shots) == 2 and i == 0:
                    cmd.append("--wide")
                if opts.fps == 60:
                    cmd.append("--final")
                if opts.inspect_3d:
                    cmd.append("--inspect")
                sp.run(cmd, check=True)
                verify_scene(target, native)
                if shots:
                    audit(shot, target)
            if shots:
                (directory / "assembly.json").write_text(
                    json.dumps(shots, indent=2), encoding="utf8"
                )
            if opts.inspect_3d:
                return
            if second:
                from sides import turn_plan

                meta = turn_plan(
                    trace,
                    second,
                    shots,
                    opts.fps,
                    int(probe(trace)[0]["nb_frames"]),
                    int(probe(second)[0]["nb_frames"]),
                )
                turnfile = directory / "turn-plan.json"
                turnfile.write_text(json.dumps(meta), encoding="utf8")
                cmd = [
                    sys.executable,
                    "-B",
                    str(HERE / "director/run.py"),
                    str(directory / "turn.mp4"),
                    "--board",
                    str(source),
                    "--hero",
                    shots[0]["hero"],
                    "--lighting",
                    opts.lighting,
                    "--placements",
                    str(mounted),
                    "--wide",
                    "--turn",
                    str(turnfile),
                ]
                if flow:
                    cmd += ["--plan", str(HERE / "director/core-flow.json")]
                if not opts.no_tin:
                    cmd.append("--tin")
                if opts.fps == 60:
                    cmd.append("--final")
                sp.run(cmd, check=True)
        else:
            render(
                source,
                trace,
                opts.models,
                opts.title,
                opts.fps,
                opts.mode == "hybrid",
                opts.hero,
                native,
            )
            if native:
                verify_scene(trace, native)
            if opts.mode == "hybrid":
                eda = directory / "eda.mp4"
                layout_clip(eda, int(probe(trace)[0]["nb_frames"]))
    stack = None
    if opts.explode_layers:
        if not eda or not trace:
            parser.error("--explode-layers requires hybrid mode")
        from layers import render as render_layers

        stack = directory / "layers.mp4"
        render_layers(source, stack, opts.fps, back_view=back)
    finish(
        eda,
        trace,
        out,
        directory,
        opts.fps,
        opts.audio,
        opts.mute,
        card,
        opts.card_seconds,
        opts.audio_start,
        flow,
        flow and layout_plan.get("copper_hold", False),
        stack,
        second,
        shots,
    )


if __name__ == "__main__":
    try:
        main()
    except sp.CalledProcessError as exc:
        sys.exit(
            f"PCB Motion: {Path(exc.cmd[0]).name} failed ({exc.returncode}). See the preceding diagnostic."
        )
    except (OSError, ValueError, RuntimeError, ImportError, zipfile.BadZipFile) as exc:
        sys.exit(f"PCB Motion: {exc}")
