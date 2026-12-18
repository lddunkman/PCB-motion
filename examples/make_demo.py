"""Generate a synthetic parser fixture. This is not a fabrication or editor project."""

from pathlib import Path
import argparse, json, zipfile

# Dimensions in mm. Each placement is ref, package, face, x, y, net names.
channels = ["VCC", "SCL", "SDA", "SYNC", "DATA", "CLK", "TX", "RX"]
pitch = [3.5 - i for i in range(8)]
pads = {
    "QFP32": [(-4, y, 1.3, 0.48) for y in pitch]
    + [(4, y, 1.3, 0.48) for y in pitch]
    + [(x, 4, 0.48, 1.3) for x in pitch]
    + [(x, -4, 0.48, 1.3) for x in pitch],
    "SO16": [(x, y, 1.3, 0.48) for x in (-3, 3) for y in pitch],
    "R0805": [(-0.9, 0, 0.8, 1.1), (0.9, 0, 0.8, 1.1)],
    "J8": [(0, 2 * y, 2.4, 1.25) for y in pitch],
}
bodies = {
    "QFP32": (6.7, 6.7, 1.15),
    "SO16": (4.5, 8, 1.4),
    "R0805": (2, 1.1, 0.55),
    "J8": (2, 16, 2),
}
parts = [
    (
        "U1",
        "QFP32",
        1,
        20,
        12,
        channels
        + ["OUT" + str(i) for i in range(8)]
        + ["A" + str(i) for i in range(16)],
    ),
    (
        "U2",
        "SO16",
        2,
        20,
        12,
        ["B" + str(i) for i in range(8)] + ["OUT" + str(7 - i) for i in range(8)],
    ),
    ("J1", "J8", 1, 2.5, 12, channels),
    ("J2", "J8", 1, 37.5, 12, ["OUT" + str(i) for i in range(8)]),
]
for i in range(8):
    parts.append((f"R{i + 1}", "R0805", 2, 10, 5 + 2 * i, ["GND", "B" + str(i)]))
    parts.append((f"R{i + 9}", "R0805", 1, 29, 19 - 2 * i, ["OUT" + str(i)] * 2))


def mil(x):
    return round(x / 0.0254, 6)


def records(rows):
    return "\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n"


def project(dest):
    rows = [
        ["DOCTYPE", "PCB", "1.0"],
        [
            "POLY",
            "outline",
            0,
            "",
            11,
            4,
            ["R", 0, mil(24), mil(40), mil(24), 0, mil(1.5)],
        ],
    ]

    def track(name, layer, *points):
        for (x, y), (a, b) in zip(points, points[1:]):
            rows.append(
                [
                    "LINE",
                    "t" + str(len(rows)),
                    0,
                    name,
                    layer,
                    *map(mil, (x, y, a, b, 0.30)),
                ]
            )

    def via(name, x, y):
        rows.append(
            ["VIA", "v" + str(len(rows)), 0, name, 0, *map(mil, (x, y, 0.32, 0.7))]
        )

    for ref, pkg, side, x, y, nets in parts:
        rows.append(
            [
                "COMPONENT",
                ref,
                0,
                side,
                mil(x),
                mil(y),
                0,
                dict(Designator=ref, Footprint=pkg, Value=pkg),
            ]
        )
        rows.extend(["PAD_NET", ref, str(i + 1), n] for i, n in enumerate(nets))
    for i, y in enumerate(pitch):
        a, b = 12 + 2 * y, 12 + y
        track(channels[i], 1, (2.5, a), (8, a), (8 + abs(y), b), (16, b))
        track(
            f"OUT{i}",
            1,
            (24, b),
            (25, b),
            (25 + abs(y) * 0.8, a),
            (28.1, a),
            (29.9, a),
            (37.5, a),
        )
        via(f"OUT{i}", 33, a)
        track(f"OUT{i}", 2, (33, a), (30, a), (30 - abs(y), b), (23, b))
        track(
            f"B{i}",
            2,
            (10.9, 12 - 2 * y),
            (12, 12 - 2 * y),
            (12 + abs(y), 12 - y),
            (17, 12 - y),
        )
        track("GND", 2, (9.1, 12 - 2 * y), (6, 12 - 2 * y))
        via("GND", 6, 12 - 2 * y)
        for sign, offset in [(1, 0), (-1, 8)]:
            name = f"A{i + offset}"
            x = 20 + y * 1.52
            track(
                name,
                1,
                (20 + y, 12 + sign * 4),
                (20 + y, 12 + sign * 5.2),
                (x, 12 + sign * (5.2 + 0.52 * abs(y))),
                (x, 12 + sign * 9.5),
            )
            via(name, x, 12 + sign * 9.5)
    files = {
        "project.json": json.dumps({"pcbs": {"demo": "Orbit"}}),
        "PCB/demo.epcb": records(rows),
    }
    for pkg, pins in pads.items():
        w, h, _ = bodies[pkg]
        lib = [
            ["DOCTYPE", "FOOTPRINT", "1.0"],
            [
                "POLY",
                "silk",
                0,
                "",
                3,
                5,
                [
                    "R",
                    mil(-w / 2 - 0.2),
                    mil(h / 2 + 0.2),
                    mil(w + 0.4),
                    mil(h + 0.4),
                    0,
                    0,
                ],
            ],
        ]
        for i, (x, y, w, h) in enumerate(pins):
            lib.append(
                [
                    "PAD",
                    "p" + str(i),
                    0,
                    "",
                    1,
                    str(i + 1),
                    mil(x),
                    mil(y),
                    0,
                    None,
                    ["RECT", mil(w), mil(h)],
                ]
            )
        files[f"FOOTPRINT/{pkg}.efoo"] = records(lib)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "x") as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)


def step(dest):
    # Optional developer dependency only. Boxes are instanced to keep the fixture small.
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Vec, gp_Trsf
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString as S
    from OCP.TDataStd import TDataStd_Name
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone

    if dest.exists():
        raise FileExistsError(dest)
    doc = TDocStd_Document(S("BinXCAF"))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def assembly(name):
        obj = tool.NewShape()
        TDataStd_Name.Set_s(obj, S(name))
        return obj

    root = assembly("Orbit")
    boxes = {}

    def place(parent, child, name, x, y, z):
        tr = gp_Trsf()
        tr.SetTranslation(gp_Vec(x, y, z))
        inst = tool.AddComponent(parent, child, TopLoc_Location(tr))
        TDataStd_Name.Set_s(inst, S(name))

    def box(parent, name, x, y, z, w, h, d):
        key = (w, h, d)
        if key not in boxes:
            boxes[key] = tool.AddShape(BRepPrimAPI_MakeBox(*key).Shape(), False)
            TDataStd_Name.Set_s(boxes[key], S(name))
        place(parent, boxes[key], name, x - w / 2, y - h / 2, z)

    box(root, "Board", 20, 12, -1.6, 40, 24, 1.6)
    for ref, pkg, side, x, y, _ in parts:
        obj = assembly(ref)
        w, h, d = bodies[pkg]

        def block(name, u, v, z, a, b, c):
            box(obj, name, u, v, z if side == 1 else -z - c, a, b, c)

        block("Body", 0, 0, 0.15, w, h, d)
        for u, v, a, b in pads[pkg]:
            block("Pin", u, v, 0, a * 0.87, b * 0.87, 0.24)
            if pkg in ("QFP32", "SO16"):
                block(
                    "Lead",
                    u * 0.88 if a > b else u,
                    v * 0.88 if a < b else v,
                    0.24,
                    a * 0.62,
                    b * 0.62,
                    0.38,
                )
        place(root, obj, ref, x, y, 0 if side == 1 else -1.6)
    tool.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.Transfer(doc, STEPControl_AsIs)
    if writer.Write(str(dest)) != IFSelect_RetDone:
        raise RuntimeError("STEP export failed")
    body = dest.read_text().split("ENDSEC;", 1)[1]
    dest.write_text(
        """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('PCB Motion synthetic test fixture'),'2;1');
FILE_NAME('demo.step','2026-01-01T00:00:00',('PCB Motion'),(''), 'Open CASCADE','PCB Motion','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));
ENDSEC;"""
        + body,
        encoding="ascii",
        newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--step", type=Path)
    opts = parser.parse_args()
    project(opts.out)
    if opts.step:
        step(opts.step)
