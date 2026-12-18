"""Read-only export from a specified, already open EasyEDA Pro PCB."""

from pathlib import Path
import subprocess as sp, json, os, gzip, hashlib, base64, shutil
import sexpdata


def cli(*args):
    exe = shutil.which("lceda-pro") or shutil.which("easyeda-pro")
    if not exe:
        raise RuntimeError("EasyEDA Pro CLI unavailable")
    p = sp.run([exe, *args], capture_output=True, encoding="utf8", timeout=310)
    if not p.stdout.strip():
        raise RuntimeError(p.stderr[:500])
    item = json.loads(p.stdout)
    if not item["ok"]:
        raise RuntimeError(str(item.get("error"))[:600])
    return item["value"]


def get(o, k):
    return [r for r in o if isinstance(r, list) and str(r[0]) == k]


def registration(board, rows):
    if Path(board).name.endswith(".pcb.json"):
        from native import verify

        return verify(board, rows)
    pcb = sexpdata.loads(Path(board).read_text(encoding="utf-8-sig"))
    fps = get(pcb, "footprint")
    byref = {
        next((p[2] for p in get(f, "property") if p[1] == "Reference"), None): f
        for f in fps
    }
    if (
        not rows
        or len(rows) != len(byref)
        or len(rows) != len(fps)
        or {r[0] for r in rows} != set(byref)
    ):
        raise ValueError("Different PCB or duplicate reference designators")
    shifts = []
    for ref, x, y, angle, layer, model in rows:
        fp = byref[ref]
        at = get(fp, "at")[0]
        side = get(fp, "layer")[0][1]
        if (layer, side) not in [(1, "F.Cu"), (2, "B.Cu")]:
            raise ValueError("Layer mismatch " + ref)
        if abs(((at[3] if len(at) > 3 else 0) - angle + 180) % 360 - 180) > 0.02:
            raise ValueError("Angle mismatch " + ref)
        shifts.append((at[1] - x * 0.0254, at[2] + y * 0.0254))
    shift = [sum(a) / len(a) for a in zip(*shifts)]
    if any(abs(v - h) > 0.02 for row in shifts for v, h in zip(row, shift)):
        raise ValueError("Component position mismatch")
    return shift


def transfer(invoke, code):
    token = "pcbMotion" + os.urandom(12).hex()
    code = (
        code
        + """if(!f?.size)throw Error('Empty EDA file');
    let t=f;
    try{const rd=f.stream().pipeThrough(new CompressionStream('gzip')).getReader();const parts=[];while(true){const x=await rd.read();if(x.done)break;parts.push(x.value)}t=new Blob(parts)}catch{}
    globalThis.%s=t;return [f.size,t.size,t!==f];"""
        % token
    )
    try:
        size, count, gz = invoke(code)
        parts = []
        block = 4 * 1024 * 1024
        for start in range(0, count, block):
            js = (
                """const t=globalThis.%s;if(!t)throw Error('Missing export stream');const slice=t.slice(%d,%d);const r=new FileReader();return await new Promise((ok,no)=>{r.onload=()=>ok(r.result.split(',')[1]);r.onerror=no;r.readAsDataURL(slice)})"""
                % (token, start, start + block)
            )
            parts.append(base64.b64decode(invoke(js), validate=True))
        raw = b"".join(parts)
        if len(raw) != count:
            raise ValueError("Short transfer")
        if gz:
            raw = gzip.decompress(raw)
        if len(raw) != size:
            raise ValueError("Incomplete data")
        return raw
    finally:
        invoke("return delete globalThis." + token)


def export(board, session, work, identity):
    def invoke(code):
        return cli(
            "invoke", "--session", session, "--timeout", "240000", "--code", code
        )

    doc = invoke("return await eda.dmt_SelectControl.getCurrentDocumentInfo()")
    if (
        doc.get("documentType") != 3
        or [doc["uuid"], doc["parentProjectUuid"]] != identity
    ):
        raise ValueError("Select a PCB first")
    guard = (
        """const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();if(d.uuid!==%s||d.parentProjectUuid!==%s)throw Error('Active board changed');"""
        % (json.dumps(doc["uuid"]), json.dumps(doc["parentProjectUuid"]))
    )

    def state():
        return invoke(
            guard
            + """const a=await eda.pcb_PrimitiveComponent.getAll();return a.map(v=>[v.getState_Designator(),v.getState_X(),v.getState_Y(),v.getState_Rotation(),v.getState_Layer(),v.getState_Model3D()?.name||null]).sort((a,b)=>a[0].localeCompare(b[0]))"""
        )

    rows = state()
    shift = registration(board, rows)
    print(
        "Matched",
        len(rows),
        "positions. Bound models:",
        sum(bool(r[5]) for r in rows),
        "Origin:",
        shift,
        flush=True,
    )
    raw = transfer(
        invoke,
        guard
        + "const f=await eda.pcb_ManufactureData.get3DFile('PCBMotion','step',['Component Model'],'Outfit',false);",
    )
    if not raw.startswith(b"ISO-10303-21") or not raw.rstrip().endswith(
        b"END-ISO-10303-21;"
    ):
        raise ValueError("Invalid STEP")
    if rows != state():
        raise ValueError("Design changed during export")
    dest = Path(work) / "native.step"
    with dest.open("xb") as f:
        f.write(raw)
    dest.with_suffix(".json").write_text(
        json.dumps(
            dict(shift=shift, parts=rows, sha256=hashlib.sha256(raw).hexdigest())
        ),
        encoding="utf8",
    )
    print("Verified STEP", len(raw), "bytes. Placement unchanged.", flush=True)
    return dest


def snapshot(session, work, kicad):
    import zipfile

    def invoke(code):
        return cli(
            "invoke", "--session", session, "--timeout", "240000", "--code", code
        )

    doc = invoke("return await eda.dmt_SelectControl.getCurrentDocumentInfo()")
    if doc.get("documentType") != 3:
        raise ValueError("Select the intended PCB document")
    identity = [doc["uuid"], doc["parentProjectUuid"]]
    guard = (
        """const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();if(d.uuid!==%s||d.parentProjectUuid!==%s)throw Error('Active board changed');"""
        % (json.dumps(identity[0]), json.dumps(identity[1]))
    )
    raw = transfer(
        invoke,
        guard
        + "const f=await eda.sys_FileManager.getProjectFile('PCBMotion',undefined,'epro');",
    )
    src = Path(work) / "current.epro"
    pcb = src.with_suffix(".kicad_pcb")
    if pcb.exists():
        raise FileExistsError(pcb)
    with src.open("xb") as f:
        f.write(raw)
    with zipfile.ZipFile(src) as z:
        from native import validate_archive

        files = validate_archive(z)
        if len(files) != 1 and kicad:
            raise ValueError("Legacy mode needs a single PCB project")
        selected = None
        if len(files) != 1:
            selected = doc["uuid"]
            if not any(Path(f).stem == selected for f in files):
                # Pro may assign new identifiers during v2 archive export.
                # Select only an unambiguous placement match, never a project title guess.
                from native import match_active

                rows = invoke(
                    guard
                    + """const a=await eda.pcb_PrimitiveComponent.getAll();return a.map(v=>[v.getState_Designator(),v.getState_X(),v.getState_Y(),v.getState_Rotation(),v.getState_Layer(),null])"""
                )
                selected = match_active(z, files, rows)
                print("Selected by active placements:", selected, flush=True)
    if not kicad:
        from native import prepare

        return prepare(src, work, select=selected), identity
    sp.run([kicad, "pcb", "import", "-o", str(pcb), str(src)], check=True)
    return pcb, identity


def digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024**2), b""):
            checksum.update(block)
    return checksum.hexdigest()


def encode_step(board, work):
    from doctor import check_runtime

    runtime = check_runtime()
    nm = runtime / "node_modules"
    script = Path(__file__).resolve().with_name("assembly.cjs")
    sp.run(
        [
            str(nm / "node-win-x64/bin/node.exe"),
            str(script),
            str(nm / "silk-reel/dist/cli.mjs"),
            str(work / "native.step"),
            str(work / "native.json"),
            str(work / "bodies.json"),
        ],
        check=True,
    )
    return seal(board, work)


def seal(board, work):
    # Lock a render cache to a single verified project snapshot.
    meta = json.loads((work / "native.json").read_text(encoding="utf-8-sig"))
    shift = registration(board, meta["parts"])
    if max(abs(a - b) for a, b in zip(shift, meta["shift"])) > 0.001:
        raise ValueError("Changed PCB origin")
    report = json.loads(
        (work / "bodies.json.report.json").read_text(encoding="utf-8-sig")
    )
    if not meta["sha256"] == digest(work / "native.step") == report["sha256"]:
        raise ValueError("Assembly did not match the project snapshot")
    refs = {r[0] for r in meta["parts"]}
    expected = {r[0] for r in meta["parts"] if r[5]}
    mapped = set(report["stats"])
    bodies = json.loads((work / "bodies.json").read_text(encoding="utf-8-sig"))
    if not mapped or not mapped <= refs or mapped != set(bodies["byRef"]):
        raise ValueError("STEP group mismatch")
    if expected - mapped:
        print("Bound but absent from STEP:", sorted(expected - mapped))
    signature = {
        "board": digest(board),
        "step": meta["sha256"],
        "bodies": digest(work / "bodies.json"),
        "manifest": digest(work / "native.json"),
        "stats": digest(work / "bodies.json.report.json"),
    }
    (work / "current.motion.json").write_text(json.dumps(signature, indent=2))
    print(
        "Verified",
        len(mapped),
        "named STEP groups,",
        len(bodies["meshes"]),
        "mesh templates",
        flush=True,
    )
    return work / "bodies.json"


def resolve(board):
    work = board.parent
    marker = (
        board.parent / "current.motion.json"
        if board.name == "current.pcb.json"
        else board.with_suffix(".motion.json")
    )
    if not marker.exists():
        if (
            board.name in ("current.kicad_pcb", "current.pcb.json")
            and (work / "native.json").exists()
        ):
            raise ValueError(
                "Native conversion incomplete. Finish live.py --resume before rendering."
            )
        return None
    checks = json.loads(marker.read_text(encoding="utf-8-sig"))
    for k, file in [
        ("board", board),
        ("step", work / "native.step"),
        ("bodies", work / "bodies.json"),
        ("manifest", work / "native.json"),
        ("stats", work / "bodies.json.report.json"),
    ]:
        if not file.is_file() or digest(file) != checks.get(k):
            raise ValueError(
                "Cache mismatch: " + k + " changed. Capture again in a new folder."
            )
    return work / "bodies.json"


def main():
    import argparse

    ap = argparse.ArgumentParser(
        description="Capture matching PCB and native 3D geometry via the official desktop CLI."
    )
    ap.add_argument("--session")
    ap.add_argument(
        "--layout-only",
        action="store_true",
        help="Capture only the active PCB layout without exporting STEP",
    )
    ap.add_argument(
        "--kicad", help="Opt into the legacy conversion path using this executable"
    )
    ap.add_argument("--work", type=Path)
    ap.add_argument(
        "--resume",
        action="store_true",
        help="Only retry local tessellation of a previously captured pair",
    )
    ap.add_argument("--list", action="store_true")
    opt = ap.parse_args()
    if opt.list:
        print(json.dumps(cli("session", "list"), ensure_ascii=False))
        return
    if not opt.work:
        ap.error("Specify --work")
    if opt.resume and opt.layout_only:
        ap.error("Cannot resume STEP with --layout-only")
    if not opt.layout_only:
        from doctor import check_runtime

        check_runtime()
    work = opt.work.resolve()
    pcb = work / "current.kicad_pcb"
    if not opt.resume:
        if not opt.session:
            ap.error("Specify --session")
        work.mkdir(parents=True, exist_ok=False)
        pcb, identity = snapshot(opt.session, work, opt.kicad)
        if opt.layout_only:

            def active(code):
                return cli(
                    "invoke",
                    "--session",
                    opt.session,
                    "--timeout",
                    "240000",
                    "--code",
                    code,
                )

            rows = active(
                "const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();if(d.uuid!==%s||d.parentProjectUuid!==%s)throw Error('Active board changed');return (await eda.pcb_PrimitiveComponent.getAll()).map(v=>[v.getState_Designator(),v.getState_X(),v.getState_Y(),v.getState_Rotation(),v.getState_Layer(),null])"
                % tuple(map(json.dumps, identity))
            )
            if rows:
                registration(pcb, rows)
            print("2D input:", pcb)
            return
        export(pcb, opt.session, work, identity)
    else:
        if (work / "current.pcb.json").exists():
            pcb = work / "current.pcb.json"
        data = json.loads((work / "native.json").read_text(encoding="utf-8-sig"))
        registration(pcb, data["parts"])
        if digest(work / "native.step") != data["sha256"]:
            raise ValueError("STEP changed")
    encode_step(pcb, work)
    print("Input for motion.py:", pcb)


if __name__ == "__main__":
    import sys, zipfile

    try:
        main()
    except (
        OSError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        sp.SubprocessError,
    ) as exc:
        sys.exit(f"PCB Motion capture: {exc}")
