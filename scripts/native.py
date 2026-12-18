"""Read EasyEDA Pro v2 project archives directly. Dimensions in mil on input, mm in scene."""

import base64, cmath, math, json, zipfile, collections
from pathlib import Path

MM = 0.0254


def unit(deg):
    return cmath.exp(1j * math.radians(deg))


def xy(z):
    return dict(x=round(z.real * MM, 7), y=round(-z.imag * MM, 7))


def arc(p, q, d):
    if abs(d) < 1e-6:
        return [q]
    if abs(d) >= 360:
        raise ValueError("Full circle arc unsupported")
    center = (p + q) / 2 + 1j * (q - p) / 2 / math.tan(math.radians(d / 2))
    n = max(3, math.ceil(abs(d) / 6))
    return [center + (p - center) * unit(d * i / n) for i in range(1, n)] + [q]


def path(data):
    a = iter(data)

    def pair():
        return complex(next(a), next(a))

    first = next(a)
    if first == "CIRCLE":
        z = pair()
        r = next(a)
        return [z + r * unit(d) for d in range(0, 361, 6)]
    if first == "R":
        p = pair()
        w, h = next(a), next(a)
        rot = unit(next(a, 0))
        radius = min(next(a, 0) or 0, w / 2, h / 2)
        if radius > 0:
            corners = [
                w - radius - 1j * radius,
                w - radius - 1j * (h - radius),
                radius - 1j * (h - radius),
                radius - 1j * radius,
            ]
            pts = [
                p + rot * (c + radius * unit(90 - i * 90 - t * 6))
                for i, c in enumerate(corners)
                for t in range(16)
            ]
            return pts + pts[:1]
        return [p + rot * z for z in [0, w, w - 1j * h, -1j * h, 0]]
    if first == "L":
        first = next(a)
    pts = [complex(first, next(a))]
    mode = "L"
    for v in a:
        if isinstance(v, str):
            mode = v
            v = next(a)
        if mode == "L":
            pts.append(complex(v, next(a)))
        elif mode in ("ARC", "CARC"):
            pts += arc(pts[-1], pair(), v)
        elif mode == "C":
            p = pts[-1]
            q = complex(v, next(a))
            r = pair()
            z = pair()
            for i in range(1, 21):
                u = i / 20
                t = 1 - u
                pts.append(t**3 * p + 3 * t * t * u * q + 3 * t * u * u * r + u**3 * z)
        else:
            raise ValueError(f"Unsupported polygon command {mode}")
    return pts


def chains(items, warnings):
    # Coalesce duplicate outline strokes. Some legacy archives contain small
    # overruns where line endpoints extend past a tangent arc.
    unique = {}
    for q in items:
        if len(q) < 2:
            continue
        key = tuple((round(z.real, 4), round(z.imag, 4)) for z in q)
        unique.setdefault(min(key, key[::-1]), q)
    items = list(unique.values())
    result = []
    worst = 0
    while items:
        ring = items.pop()[:]
        while True:
            d = abs(ring[0] - ring[-1])
            if d < 0.05:
                break
            matches = [
                (abs(ring[-1] - q[j]), i, j)
                for i, q in enumerate(items)
                for j in (0, -1)
            ]
            gap, i, j = min(matches, default=(1e10, 0, 0))
            if d <= gap and len(ring) > 3 and d <= 20.01:
                worst = max(worst, d)
                ring[-1] = ring[0]
                break
            if gap > 20.01:
                raise ValueError("Open outline: check board geometry")
            other = items.pop(i)
            if j:
                other.reverse()
            worst = max(gap, worst)
            if len(other) > 2 and len(ring) == 2:
                ring[-1] = other[0]
            ring.extend(other[1:])
        if len(ring) > 3:
            result.append(ring[:-1])
    if not result:
        raise ValueError("No closed board outline")
    if worst > 0.05:
        warnings.append(
            dict(
                code="outline-snap",
                message=f"Joined outline ends up to {worst * MM:.4f} mm apart. Check shape.",
            )
        )
    return result


def validate_archive(z):
    entries = z.infolist()
    if len(entries) > 50000 or sum(x.file_size for x in entries) > 1024**3:
        raise ValueError("Oversized .epro archive (limit 1 GiB or 50,000 entries)")
    if any(x.flag_bits & 1 for x in entries):
        raise ValueError("Encrypted project. Export a readable .epro from the editor.")
    names = [x.filename.casefold() for x in entries if not x.is_dir()]
    if len(set(names)) != len(names):
        raise ValueError("Ambiguous duplicate archive entries")
    return [f for f in z.namelist() if f.lower().endswith(".epcb")]


def records(z, f):
    rows = []
    with z.open(f) as stream:
        for i, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line.decode("utf-8-sig"))
            except ValueError as exc:
                raise ValueError(f"Invalid record in {f} at line {i}") from exc
            if not isinstance(r, list) or not r or not isinstance(r[0], str):
                raise ValueError(f"Expected a record array in {f} at line {i}")
            rows.append(r)
    return rows


def match_active(z, files, placements):
    actual = {r[0]: r[1:5] for r in placements}
    if not actual or len(actual) != len(placements):
        raise ValueError("Duplicate or missing references")
    matches = []
    for f in files:
        rows = records(z, f)
        refs = {}
        for r in rows:
            if r[0] == "ATTR":
                i = 5 if isinstance(r[5], str) else 7
                if r[i] == "Designator":
                    refs[r[3]] = r[i + 1]
        parts = [r for r in rows if r[0] == "COMPONENT"]
        for part in parts:
            if len(part) > 7 and isinstance(part[7], dict) and "Designator" in part[7]:
                refs.setdefault(part[1], part[7]["Designator"])
        if len(parts) != len(actual) or {refs.get(r[1]) for r in parts} != set(actual):
            continue
        for r in parts:
            x, y, a, side = actual[refs[r[1]]]
            if (
                side != r[3]
                or max(abs(x - r[4]), abs(y - r[5])) > 0.05
                or abs((a - r[6] + 180) % 360 - 180) > 0.02
            ):
                break
        else:
            matches.append(f)
    if len(matches) != 1:
        raise ValueError(
            "Could not uniquely match active board. Check offline --select and matching STEP."
        )
    return matches[0]


def read(src, select=None):
    with zipfile.ZipFile(src) as z:
        boards = validate_archive(z)
        if not boards:
            raise ValueError(
                "No .epcb found. Export a compatible EasyEDA Pro .epro archive."
            )
        manifests = [x for x in z.namelist() if Path(x).name.lower() == "project.json"]
        if len(manifests) > 1:
            raise ValueError(
                "Multiple project.json files. Export one project at a time."
            )
        project = json.loads(z.read(manifests[0])) if manifests else {}
        if not isinstance(project, dict) or not isinstance(
            project.get("pcbs", {}), dict
        ):
            raise ValueError("Invalid project.json: expected a pcbs mapping")
        titles = project.get("pcbs", {})
        candidates = [
            f
            for f in boards
            if not select
            or any(
                select.casefold() == str(value).casefold()
                for value in (
                    f,
                    Path(f).name,
                    Path(f).stem,
                    titles.get(Path(f).stem, ""),
                )
            )
        ]
        if len(candidates) != 1:
            options = [(f, titles.get(Path(f).stem, "")) for f in boards]
            raise ValueError(
                f"Use --select to choose exactly one PCB. Available: {options[:50]}"
            )
        board = candidates[0]
        rows = records(z, board)
        libs = {}
        for f in z.namelist():
            if not f.lower().endswith(".efoo"):
                continue
            key = Path(f).stem
            if key in libs:
                raise ValueError(f"Duplicate footprint ID: {key}")
            libs[key] = records(z, f)
        # A board can embed footprint documents ahead of its own record stream.
        sections = [i for i, r in enumerate(rows) if r[0] == "DOCTYPE"]
        if len(sections) > 1:
            docs = [rows[i:j] for i, j in zip(sections, sections[1:] + [len(rows)])]
            main = [d for d in docs if d[0][1] == "PCB"]
            if len(main) != 1:
                raise ValueError("Ambiguous embedded PCB document")
            rows = main[0]
            for d in docs:
                if d[0][1] != "FOOTPRINT":
                    continue
                head = next(r[1] for r in d if r[0] == "HEAD")
                libs[head["uuid"]] = d
                project.setdefault("footprints", {})[head["uuid"]] = head
        for f in z.namelist():
            if f.lower().endswith(".epour") and Path(f).stem == Path(board).stem:
                rows += records(z, f)
            if f.lower().endswith(".ecop"):
                try:
                    owner = base64.b64decode(Path(f).stem + "===").decode()
                except Exception:
                    continue
                if owner.startswith(Path(board).stem + "_"):
                    for r in records(z, f):
                        if r[0] == "POURED":
                            if len(r) == 5:
                                r.insert(2, owner.split("_")[-1])
                            rows.append(r)
        try:
            return scene(rows, libs, board, project)
        except (
            KeyError,
            IndexError,
            TypeError,
            StopIteration,
            AttributeError,
            OverflowError,
        ) as exc:
            raise ValueError(
                f"Malformed or unsupported geometry in {board} ({type(exc).__name__}). Check export format."
            ) from exc


def scene(rows, libs, name, project):
    by = collections.defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    attr = collections.defaultdict(dict)
    for r in by["ATTR"]:
        j = 5 if isinstance(r[5], str) else 7
        attr[r[3]][r[j]] = r[j + 1]
    padnets = {(r[1], str(r[2])): r[3] for r in by["PAD_NET"]}
    names = {1: "F.Cu", 2: "B.Cu"}
    for l in by["LAYER"]:
        if 15 <= l[1] <= 46 and int(l[4]) & 1:
            names[l[1]] = f"In{l[1] - 14}.Cu"
    cu = {
        names[i]: dict(traces=[], vias=[], pads=[], zones=[])
        for i in [1, *sorted(set(names) - {1, 2}), 2]
    }
    silk = {s + ".SilkS": dict(lines=[], texts=[]) for s in "FB"}
    layers = [
        dict(
            id=l,
            name=l,
            kind="copper" if l in cu else "silk",
            side=l[0] if l[0] in "FB" else "inner",
        )
        for l in [*cu, *silk]
    ]
    layers.append(dict(id="Edge.Cuts", name="Edge.Cuts", kind="outline", side=None))
    nets = {}
    refs = {}
    edges = []
    drills = []
    warnings = []
    stats = collections.Counter()

    def ident(t):
        stats[t] += 1
        return t + ":" + str(stats[t])

    def bind(o, kind, net, ref=None):
        if not net:
            return o
        n = nets.setdefault(net, dict(id=len(nets) + 1, name=net, nodeRefs=[]))
        o["netId"] = n["id"]
        a = dict(elementKind=kind, elementId=o["id"])
        if ref:
            a["footprintRef"] = ref
        n["nodeRefs"].append(a)
        return o

    def add_line(r, transform=lambda z: z, flip=False, ref=None):
        layer = r[4]
        if flip:
            layer = {1: 2, 2: 1, 3: 4, 4: 3}.get(layer, layer)
        if layer not in names and layer not in (3, 4, 11):
            return
        if r[0] == "POLY" and not r[6] and layer in (3, 4):
            warnings.append(
                dict(code="empty-silk", message=f"Empty silk stroke {r[1]} in {ref}")
            )
            return
        if r[0] == "POLY":
            q = path(r[6])
            width = r[5]
        else:
            p, z = complex(*r[5:7]), complex(*r[7:9])
            q = [p, z] if r[0] == "LINE" else [p, *arc(p, z, r[9])]
            width = r[9 if r[0] == "LINE" else 10]
        q = list(map(transform, q))
        if layer == 11:
            edges.append(q)
            return
        if layer in names:
            tr = dict(id=ident("traces"), points=list(map(xy, q)), width=MM * width)
            cu[names[layer]]["traces"].append(bind(tr, "trace", r[3]))
        else:
            key = "F.SilkS" if layer == 3 else "B.SilkS"
            line = dict(id=ident("silk"), points=list(map(xy, q)), width=MM * width)
            if ref:
                line["ref"] = ref
                refs[ref]["silkRefs"].append(line["id"])
            silk[key]["lines"].append(line)

    for tag in ("LINE", "ARC", "POLY"):
        for r in by[tag]:
            add_line(r)
    for r in by["VIA"]:
        v = dict(
            id=ident("vias"), pos=xy(complex(*r[5:7])), drill=r[7] * MM, dia=r[8] * MM
        )
        cu["F.Cu"]["vias"].append(bind(v, "via", r[3]))
    for comp in by["COMPONENT"] + [["boardpads", "@pads", 0, 1, 0, 0, 0, {}]]:
        standalone = comp[0] == "boardpads"
        uid = comp[1]
        dev = project.get("devices", {}).get(attr[uid].get("Device"), {})
        info = {**dev.get("attributes", {}), **(comp[7] or {}), **attr[uid]}
        ref = info.get("Designator")
        lib = info.get("Footprint")
        if standalone:
            ref = "@board"
            lib = "@pads"
            libs[lib] = by["PAD"]
        if not ref or ref in refs or lib not in libs:
            raise ValueError(f"Check reference or embedded footprint {uid} {ref} {lib}")
        side = comp[3]
        origin = complex(*comp[4:6])
        angle = comp[6]
        flip = side == 2
        if side not in (1, 2):
            raise ValueError("Component outside assembly layers")

        def transform(z):
            return origin + unit(angle) * (z.conjugate() if flip else z)

        f = refs[ref] = dict(
            ref=ref,
            layer=names[side],
            pos=xy(origin),
            rot=angle,
            models=[],
            padRefs=[],
            silkRefs=[],
            footprint=project.get("footprints", {}).get(lib, {}).get("title") or lib,
            value=info.get("Manufacturer Part")
            or dev.get("title")
            or info.get("Value")
            or ref,
        )
        if (
            str(info.get("DNP", "")).strip().lower() in ("true", "yes", "1", "dnp")
            or str(info.get("Do Not Populate", "")).strip().lower()
            in ("true", "yes", "1")
            or str(info.get("Add into PCB Assembly", "")).strip().lower()
            in ("false", "no", "0")
        ):
            f["dnp"] = True
        if standalone:
            del refs[ref]
        for r in libs[lib]:
            if r[0] in ("LINE", "ARC", "POLY"):
                add_line(r, transform, flip, ref)
            if r[0] != "PAD":
                continue
            padnum = str(r[5])
            spec = r[10]
            pos = transform(complex(*r[6:8]))
            kind = spec[0]
            hole = r[9][1] * MM if r[9] and r[4] in (0, 12) and r[9][1] > 0.2 else 0
            if hole:
                drills.append(
                    dict(id=ident("drills"), pos=xy(pos), dia=hole, plated=bool(r[15]))
                )
            if r[4] not in (0, 1, 2, 12):
                continue
            if kind == "POLY":
                if isinstance(spec[1][0], list):
                    q = path(spec[1][0])
                else:
                    q = [(v - complex(*r[6:8])) * unit(-r[8]) for v in path(spec[1])]
                sx = 2 * max(abs(v.real) for v in q)
                sy = 2 * max(abs(v.imag) for v in q)
            else:
                sx = spec[1]
                sy = spec[2] if len(spec) > 2 and kind != "NGON" else sx
            shape = (
                ("circle" if sx == sy else "oval")
                if kind in ("ROUND", "ELLIPSE", "OVAL")
                else "rect"
            )
            p = dict(
                id=ident("pads"),
                num=padnum,
                footprintRef=ref,
                pos=xy(pos),
                rot=angle + (-1 if flip else 1) * r[8],
                size=dict(x=sx * MM, y=sy * MM),
                shape=shape,
                hole=hole,
            )
            if kind == "POLY":
                p["poly"] = [
                    xy(transform(complex(*r[6:8]) + v * unit(r[8]))) for v in q
                ]
            bind(p, "pad", padnets.get((uid, padnum), r[3]), ref)
            if standalone:
                p.pop("footprintRef")
            f["padRefs"].append(p["id"])
            target = cu if r[4] in (0, 12) else [names[3 - r[4] if flip else r[4]]]
            for key in target:
                cu[key]["pads"].append(p)
    pours = {r[1]: r for r in by["POUR"]}
    for r in by["TEARDROP"]:
        if r[3] in names and isinstance(r[4], list):
            pts = list(map(xy, path(r[4])))
            cu[names[r[3]]]["zones"].append(
                bind(dict(id=ident("zones"), outline=pts, fills=[pts]), "zone", r[2])
            )
    for r in by["POURED"] + by["FILL"]:
        parent = pours.get(r[2]) if r[0] == "POURED" else r
        if not parent or parent[4] not in names:
            continue
        polys = r[5] if r[0] == "POURED" else r[7]
        factor = 10 if r[0] == "POURED" else 1
        # Plane fills in legacy exports encode sweep angles in tenths of a degree.
        if r[0] == "FILL" and any(
            abs(a[i + 1]) > 360
            for a in polys
            for i, v in enumerate(a)
            if v in ("ARC", "CARC")
        ):
            polys = [
                [
                    v * 0.1 if i and a[i - 1] in ("ARC", "CARC") else v
                    for i, v in enumerate(a)
                ]
                for a in polys
            ]
        rings = [[xy(v * factor) for v in path(a)] for a in polys if a]
        if not rings:
            continue
        # Keep holes connected with doubled zero-area bridges for the WebGL fill.
        contour = rings[0] + rings[0][:1]
        for hole in rings[1:]:
            contour.extend(hole + hole[:1] + rings[0][:1])
        z = dict(id=ident("zones"), outline=rings[0], fills=[contour], rings=[rings])
        cu[names[parent[4]]]["zones"].append(bind(z, "zone", parent[3]))
    if pours and not by["POURED"]:
        warnings.append(
            dict(
                code="pours",
                message="No cached poured copper. Only explicit geometry rendered.",
            )
        )

    rings = chains(edges, warnings)
    outline = [
        dict(
            id=ident("outline"),
            points=list(map(xy, q)),
            closed=True,
            layerId="Edge.Cuts",
        )
        for q in rings
    ]
    points = [p for r in outline for p in r["points"]]
    bbox = {
        label: {axis: op(p[axis] for p in points) for axis in ["x", "y"]}
        for label, op in [("min", min), ("max", max)]
    }
    if any(
        not math.isfinite(v) for node in bbox.values() for v in node.values()
    ) or any(bbox["max"][k] - bbox["min"][k] < 1e-5 for k in ("x", "y")):
        raise ValueError("Invalid board dimensions")
    return dict(
        source=dict(format="easyeda-pro", files=[name], boardName=Path(name).stem),
        stackup=dict(
            thickness=sum(
                (l[3] or 0) * MM
                for l in by["LAYER_PHYS"]
                if l[1] in names or l[1] >= 101
            )
            or 1.6
        ),
        layers=layers,
        bbox=bbox,
        outline=outline,
        copper=cu,
        silkscreen=silk,
        footprints=list(refs.values()),
        nets=list(nets.values()),
        drill=drills,
        warnings=warnings,
        stats={
            k: stats[k] for k in ("pads", "traces", "vias", "zones", "texts", "drills")
        },
    )


def prepare(src, work, step=None, select=None):
    """Build fresh scene, optionally attach matching EasyEDA Outfit STEP."""
    from live import digest, encode_step
    import shutil

    src = Path(src).resolve(strict=True)
    b = read(src, select)
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    target = work / "current.pcb.json"
    if any(
        (work / x).exists()
        for x in (
            "current.pcb.json",
            "native.step",
            "native.json",
            "current.motion.json",
            "bodies.json",
            "bodies.json.report.json",
        )
    ):
        raise FileExistsError("Use a new scene folder")
    if step:
        from doctor import check_runtime

        if not Path(step).is_file():
            raise FileNotFoundError(step)
        with Path(step).open("rb") as f:
            if not f.read(50).lstrip().startswith(b"ISO-10303-21"):
                raise ValueError("Expected an Outfit STEP file")
        check_runtime()
    b["source"]["sha256"] = digest(src)
    with target.open("x", encoding="utf8") as f:
        json.dump(b, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(
        "EasyEDA Pro native",
        len(b["footprints"]),
        "placements",
        b["stats"],
        list(b["copper"]),
        b["warnings"],
        flush=True,
    )
    if step:
        dest = work / "native.step"
        shutil.copyfile(step, dest)
        rows = [
            [
                f["ref"],
                f["pos"]["x"] / MM,
                -f["pos"]["y"] / MM,
                f["rot"],
                1 if f["layer"] == "F.Cu" else 2,
                None,
            ]
            for f in b["footprints"]
        ]
        (work / "native.json").write_text(
            json.dumps(dict(shift=[0, 0], parts=rows, sha256=digest(dest))),
            encoding="utf8",
        )
        encode_step(target, work)
    return target


def verify(board, rows):
    b = json.loads(Path(board).read_text(encoding="utf8"))
    refs = {f["ref"]: f for f in b["footprints"]}
    if not rows or len(rows) != len(refs) or len(set(r[0] for r in rows)) != len(rows):
        raise ValueError("Placement count mismatch")
    for ref, x, y, theta, side, _ in rows:
        f = refs[ref]
        if (
            f["layer"] != {1: "F.Cu", 2: "B.Cu"}[side]
            or abs((theta - f["rot"] + 180) % 360 - 180) > 0.02
            or max(abs(f["pos"]["x"] - x * MM), abs(f["pos"]["y"] + y * MM)) > 0.02
        ):
            raise ValueError("Placement mismatch " + ref)
    return [0, 0]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--step", type=Path)
    parser.add_argument("--select")
    a = parser.parse_args()
    try:
        print(prepare(a.project, a.work, a.step, a.select))
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
