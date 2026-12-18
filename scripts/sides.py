"""Plan assembly shots by placement side. Never count pad layers as parts."""

import json, re
from pathlib import Path


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def mounted(fp, native):
    ref = fp["ref"]
    if not fp["padRefs"] or "*" in ref or ref.startswith("#") or fp.get("dnp"):
        return False
    if re.match(r"^(H|MH|FID|G|LOGO|REF|NT|MK)\d*$", ref, re.I):
        return False
    if ref not in native:
        if re.match(r"^(TP|JP|KEY)\d*$", ref, re.I) or re.search(
            r"fiducial|mounting|logo|test[ _-]?point|NPTH",
            str(fp.get("footprint", "")),
            re.I,
        ):
            return False
        if len(fp["padRefs"]) == 1 and not fp.get("models"):
            return False
    return True


DEFAULT_BACK_MIN = 6


def plan_sides(board, rows, stats, hero=None, other=None, back_min=DEFAULT_BACK_MIN):
    if type(back_min) is not int or back_min < 1:
        raise ValueError("Back minimum must be a positive integer")
    rows = list(rows)
    placement = {r[0]: r[4] for r in rows}
    fps = {f["ref"]: f for f in board["footprints"]}
    if (
        len(placement) != len(rows)
        or len(fps) != len(board["footprints"])
        or set(fps) != set(placement)
    ):
        raise ValueError("Ambiguous placement references")
    groups = {1: [], 2: []}
    for ref, fp in fps.items():
        side = placement[ref]
        if (
            side not in groups
            or fp["layer"] != {1: "F.Cu", 2: "B.Cu"}[side]
            or (ref in stats and stats[ref]["side"] != side)
        ):
            raise ValueError("PCB and STEP sides disagree: " + ref)
        if mounted(fp, stats):
            groups[side].append(ref)

    def rank(r):
        return (
            bool(re.match(r"^(U|IC)\d", r, re.I)),
            len(fps[r]["padRefs"]),
            -len(r),
            r,
        )

    def choose(pool, specified):
        valid = [r for r in pool if r in stats]
        if not valid:
            raise ValueError(
                "Populated side has no usable STEP bodies. Check " + str(pool)
            )
        if specified and specified not in valid:
            raise ValueError("Hero missing, unmodelled or on wrong side: " + specified)
        return specified or max(valid, key=rank)

    # By default a double-sided film finishes on the populated front.
    # An explicitly selected hero always chooses its own face first.
    default_pool = (
        groups[2]
        if groups[1] and len(groups[2]) >= back_min
        else (groups[1] or groups[2])
    )
    if other and not hero:
        if other not in placement or other not in groups[placement[other]]:
            raise ValueError("Unpopulated or unknown second hero: " + other)
        default_pool = groups[3 - placement[other]]
    lead = choose((groups[1] + groups[2]) if hero else default_pool, hero)
    first = placement[lead]
    # Only skip a sparse physical B.Cu when there is a populated front.
    # An explicitly requested back hero or opposite hero takes precedence.
    skip_back = first == 1 and other is None and 0 < len(groups[2]) < back_min
    shots = []
    for side, ref in [(first, lead), (3 - first, other)]:
        if side == 2 and skip_back:
            continue
        members = sorted(groups[side])
        if not members:
            if ref:
                raise ValueError("No placements for second hero")
            continue
        shots.append(
            dict(
                side=side,
                face="F.Cu" if side == 1 else "B.Cu",
                hero=choose(members, ref),
                refs=members,
                missingSTEP=sorted(set(members) - set(stats)),
            )
        )
    if skip_back:
        shots[0].update(
            skippedBack=sorted(groups[2]),
            backMin=back_min,
            skippedBackMissingSTEP=sorted(set(groups[2]) - set(stats)),
        )
    return shots


def audit(shot, trace):
    events = json.loads(read(trace.with_suffix(".json")))["events"]
    scene = json.loads(read(trace.with_suffix(".scene.json")))
    refs = [e["ref"] for e in events]
    expected = set(shot["refs"])
    actual = set(refs)
    if (
        not refs
        or refs[0] != shot["hero"]
        or len(actual) != len(refs)
        or actual != expected
    ):
        raise ValueError(
            f"{shot['face']} missing {sorted(expected - actual)}, extra {sorted(actual - expected)} or duplicate/incorrect hero"
        )
    if set(scene["usedRefs"]) != expected - set(shot["missingSTEP"]) or set(
        scene["approximate"]
    ) != set(shot["missingSTEP"]):
        raise ValueError("Unexpected STEP substitutions")
    clipped = [e["ref"] for e in events if not e["inFrame"]]
    if clipped:
        raise ValueError("Reframe clipped landings: " + str(clipped))
    shot.update(
        landings=len(refs),
        native=len(scene["usedRefs"]),
        scene=trace.with_suffix(".scene.json").name,
    )
    print(
        shot["face"], len(refs), "landings, estimated:", shot["missingSTEP"], flush=True
    )


def badge(path, shot):
    import cv2 as cv, numpy as np

    # Match the routing captions. Place the side identifier on a separate line.
    im = np.zeros((100, 287, 4), np.uint8)
    im[:] = (19, 13, 9, 214)
    ink = (255, 183, 83, 255) if shot["side"] == 2 else (97, 203, 255, 255)
    im[5:-5, :5] = ink
    title = "BACK   /  B.Cu" if shot["side"] == 2 else "FRONT  /  F.Cu"
    cv.putText(
        im,
        title,
        (21, 41),
        cv.FONT_HERSHEY_DUPLEX,
        0.95,
        (249, 247, 241, 255),
        2,
        cv.LINE_AA,
    )
    n = shot["landings"]
    cv.putText(
        im,
        f"{n:02}  COMPONENT" + ("S" if n != 1 else ""),
        (22, 78),
        cv.FONT_HERSHEY_SIMPLEX,
        0.66,
        ink,
        1,
        cv.LINE_AA,
    )
    cv.imencode(".png", im)[1].tofile(str(path))


def turn_plan(first, second, shots, fps, first_n, second_n):
    def pose(path, n, phase):
        data = json.loads(read(path.with_suffix(".json")))
        return dict(shots=data["shots"], frames=n, phase=phase)

    hold = round(1.5 * 60 / 130 * fps)
    return dict(
        hero=shots[1]["hero"],
        start=pose(first, first_n, (first_n - hold) / first_n),
        end=pose(second, second_n, 3 / 25),
    )


def join(cmd, filters, work, idx, src, seconds, fps, second, shots, first_span, turn):
    # Replace the end of the posed hold and the unpopulated opening with a
    # native half-turn. The second hero starts falling at beat 3.1.
    nf = lambda beats: round(beats * 60 / 130 * fps)
    extra = nf(18)
    hold = nf(1.5)
    start = round(seconds * fps) - hold
    count = extra + hold - nf(4)
    cmd += ["-i", str(second), "-i", str(turn)]
    for i, shot in enumerate(shots):
        tag = Path(work) / ("face" + str(i) + ".png")
        badge(tag, shot)
        cmd += ["-i", str(tag)]
    norm = f"fps={fps},settb=AVTB,setpts=PTS-STARTPTS,setsar=1,format=yuv420p"
    filters.extend(
        [
            f"{src}fps={fps},trim=end_frame={start},{norm}[first]",
            f"[{idx + 1}:v]{norm}[turn]",
            f"[{idx}:v]trim=start_frame={nf(3)},settb=AVTB,setpts=(PTS-STARTPTS)*{count}/{nf(25) - nf(3)},fps={fps},tpad=stop=3:stop_mode=clone,trim=end_frame={count},{norm}[second]",
            f"[first][turn][second]concat=n=3:v=1:a=0,fps={fps},format=yuv420p[both]",
        ]
    )
    current = "[both]"
    for i, at in enumerate([seconds - first_span + 0.07, (start + nf(4)) / fps + 0.03]):
        # Trim the alpha animation to a transparent last frame, repeated by overlay.
        filters.append(
            f"[{idx + 2 + i}:v]loop=loop={round(2.35 * fps)}:size=1:start=0,settb=AVTB,setpts=N/{fps}/TB,format=rgba,fade=t=in:st=0:d=0.15:alpha=1,fade=t=out:st=1.94:d=0.30:alpha=1,setpts=PTS+{max(0, at)}/TB[badge{i}]"
        )
        filters.append(f"{current}[badge{i}]overlay=54:44:eof_action=pass[face{i}]")
        current = f"[face{i}]"
    return current, extra / fps
