"""Rendering adapters for the EasyEDA Pro scene. No external CAD tools."""

import math


def pt(p):
    return p["x"], p["y"]


def layout(b):
    # Input to the existing EDA camera and graph code, in memory only.
    items = []
    parts = {}
    for f in b["footprints"]:
        ref = f["ref"]
        row = [
            "footprint",
            f.get("footprint", ref),
            ["property", "Reference", ref],
            ["at", *pt(f["pos"]), f["rot"]],
            ["layer", f["layer"]],
        ]
        parts[ref] = row
        items.append(row)
    for outline in b["outline"]:
        pts = outline["points"]
        for a, z in zip(pts, pts[1:] + (pts[:1] if outline["closed"] else [])):
            if a != z:
                items.append(
                    [
                        "gr_line",
                        ["start", *pt(a)],
                        ["end", *pt(z)],
                        ["layer", "Edge.Cuts"],
                    ]
                )
    nets = {n["id"]: n["name"] for n in b["nets"]}

    def net(item):
        return ["net", nets.get(item.get("netId"), "")]

    seen = set()
    for layer, c in b["copper"].items():
        for tr in c["traces"]:
            for a, z in zip(tr["points"], tr["points"][1:]):
                items.append(
                    [
                        "segment",
                        ["start", *pt(a)],
                        ["end", *pt(z)],
                        ["width", tr["width"]],
                        ["layer", layer],
                        net(tr),
                    ]
                )
        for via in c["vias"]:
            items.append(
                [
                    "via",
                    ["at", *pt(via["pos"])],
                    ["size", via["dia"]],
                    ["drill", via["drill"]],
                    net(via),
                ]
            )
        for p in c["pads"]:
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            if "footprintRef" not in p and "@board" not in parts:
                parts["@board"] = [
                    "footprint",
                    "loose pads",
                    ["property", "Reference", "@board"],
                    ["at", 0, 0, 0],
                    ["layer", "F.Cu"],
                ]
                items.append(parts["@board"])
            row = parts[p.get("footprintRef", "@board")]
            rot = math.radians(row[3][3])
            x, y = pt(p["pos"])
            v = complex(x - row[3][1], y - row[3][2]) * complex(
                math.cos(rot), math.sin(rot)
            )
            row.append(
                [
                    "pad",
                    p["num"],
                    "smd",
                    p["shape"],
                    ["at", v.real, v.imag, p["rot"]],
                    ["size", *pt(p["size"])],
                    ["layers", layer],
                    net(p),
                    ["drill", p.get("hole", 0)],
                ]
            )
    for layer, c in b["silkscreen"].items():
        for tr in c["lines"]:
            row = parts.get(tr.get("ref"))
            if not row:
                continue
            rot = math.radians(row[3][3])

            def local(a):
                v = complex(a["x"] - row[3][1], a["y"] - row[3][2]) * complex(
                    math.cos(rot), math.sin(rot)
                )
                return (v.real, v.imag)

            for a, z in zip(tr["points"], tr["points"][1:]):
                row.append(
                    [
                        "fp_line",
                        ["start", *local(a)],
                        ["end", *local(z)],
                        ["layer", layer],
                    ]
                )
    return items


def plots(b):
    import cv2 as cv
    import numpy as np

    lo, hi = map(lambda p: np.array(pt(p)), (b["bbox"]["min"], b["bbox"]["max"]))
    scale = min(54.0, 2600 / max(hi - lo))
    w, h = np.ceil((hi - lo) * scale).astype(int) + 5

    def xy(p):
        return tuple(map(int, np.rint((np.array(pt(p)) - lo) * scale + 2)))

    def path(seq):
        return np.array([xy(v) for v in seq], np.int32)

    mask = np.zeros((h, w), np.uint8)
    cv.fillPoly(
        mask,
        [path(r["points"]) for r in b["outline"] if r["closed"]],
        255,
        lineType=cv.LINE_AA,
    )
    if np.count_nonzero(mask) < 0.05 * w * h:
        raise ValueError("No valid PCB outline")
    via = [v for c in b["copper"].values() for v in c["vias"]]
    result = []
    for name, c in b["copper"].items():
        im = np.zeros_like(mask)
        for z in c["zones"]:
            for group in z.get("rings", [[f] for f in z["fills"]]):
                cv.fillPoly(
                    im, [path(poly) for poly in group], 255, lineType=cv.LINE_AA
                )
        for tr in c["traces"]:
            cv.polylines(
                im,
                [path(tr["points"])],
                False,
                255,
                max(1, round(scale * tr["width"])),
                cv.LINE_AA,
            )
        for pad in c["pads"]:
            center = xy(pad["pos"])
            size = tuple(np.array(pt(pad["size"])) * scale)
            if pad["shape"] in ("oval", "circle"):
                cv.ellipse(im, (center, size, -pad["rot"]), 255, -1, cv.LINE_AA)
            elif pad.get("poly"):
                cv.fillPoly(im, [path(pad["poly"])], 255, lineType=cv.LINE_AA)
            else:
                cv.fillConvexPoly(
                    im,
                    np.rint(cv.boxPoints((center, size, -pad["rot"]))).astype(np.int32),
                    255,
                    cv.LINE_AA,
                )
        for v in via:
            cv.circle(
                im,
                xy(v["pos"]),
                max(1, round(v["dia"] * scale / 2)),
                255,
                -1,
                cv.LINE_AA,
            )
        for v in via + b["drill"]:
            cv.circle(
                im,
                xy(v["pos"]),
                max(1, round(v.get("drill", v.get("dia")) * scale / 2)),
                0,
                -1,
                cv.LINE_AA,
            )
        result.append(cv.bitwise_and(im, mask))
    return list(b["copper"]), result, mask
