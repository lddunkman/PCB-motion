"""Render an exploded view from actual KiCad copper plots."""

import argparse, subprocess, tempfile, shutil
from pathlib import Path
import numpy as np
import cv2
import json
import sexpdata


def allof(o, k):
    return [i for i in o if isinstance(i, list) and str(i[0]) == k]


def render(board, out, fps=60, seconds=240 / 130, kicad=None, back_view=False):
    board = Path(board).resolve()
    out = Path(out).resolve()
    if out.exists():
        raise FileExistsError(out)
    if board.name.endswith(".pcb.json"):
        from native_view import plots

        copper, layers, mask = plots(json.loads(board.read_text(encoding="utf8")))
        h, w = mask.shape
    else:
        import pymupdf

        kicad = kicad or shutil.which("kicad-cli")
        if not kicad:
            raise RuntimeError("KiCad CLI not found")
        pcb = sexpdata.loads(board.read_text(encoding="utf-8-sig"))
        layerdef = allof(pcb, "layers")[0][1:]
        copper = [
            str(x[1])
            for x in layerdef
            if isinstance(x, list)
            and len(x) > 1
            and (
                str(x[1]) in ("F.Cu", "B.Cu")
                or (str(x[1]).startswith("In") and str(x[1]).endswith(".Cu"))
            )
        ]
        if len(copper) < 2:
            raise ValueError("Expected at least two declared copper layers")
        with tempfile.TemporaryDirectory(prefix="pcb-layers-") as temp:

            def plot(layer, name):
                path = Path(temp) / name
                subprocess.run(
                    [
                        str(kicad),
                        "pcb",
                        "export",
                        "svg",
                        "--mode-single",
                        "--layers",
                        layer,
                        "--fit-page-to-board",
                        "--exclude-drawing-sheet",
                        "--black-and-white",
                        "--drill-shape-opt",
                        "2",
                        "-o",
                        str(path),
                        str(board),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
                doc = pymupdf.open(str(path))
                pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(8, 8), alpha=True)
                return (
                    np.frombuffer(pix.samples, np.uint8)
                    .reshape(pix.height, pix.width, 4)
                    .copy()[:, :, 3]
                )

            edge = plot("Edge.Cuts", "edge.svg")
            layers = [plot(layer, f"layer{i}.svg") for i, layer in enumerate(copper)]
        h, w = edge.shape
        if any(x.shape != edge.shape for x in layers):
            raise ValueError("Layer dimensions do not match")
        edges = cv2.copyMakeBorder(
            (edge > 40).astype(np.uint8) * 255, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=0
        )
        edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        contours, _ = cv2.findContours(
            edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        if not contours:
            raise ValueError("Board outline unavailable")
        outer = max(contours, key=cv2.contourArea)
        mask = np.zeros_like(edges)
        cv2.drawContours(mask, [outer], -1, 255, -1)
        mask = mask[8:-8, 8:-8]
        if np.count_nonzero(mask) < w * h * 0.05:
            raise ValueError("Invalid board outline")
    if back_view:
        copper = copper[::-1]
        layers = [cv2.flip(im, 1) for im in layers[::-1]]
        mask = cv2.flip(mask, 1)
    # Transparent circuit plates retain true outlines, traces, pads and drill voids.
    textures = []
    for i, copper_alpha in enumerate(layers):
        color = np.array((56, 151, 255) if i % 2 == 0 else (255, 218, 40), np.float32)
        if len(layers) == 6:
            color = np.array(
                [
                    (252, 159, 61),
                    (230, 193, 68),
                    (180, 207, 90),
                    (89, 216, 185),
                    (37, 173, 255),
                    (65, 92, 255),
                ][i],
                np.float32,
            )
        a = mask / 255.0
        tr = (copper_alpha / 255.0) * a
        rgb = np.empty((h, w, 4), np.uint8)
        for j in range(3):
            rgb[:, :, j] = np.clip(color[j] * (0.05 * a + 0.49 * tr), 0, 255)
        rgb[:, :, 3] = np.clip(95 * a + 120 * tr, 0, 255)
        contours2, _ = cv2.findContours(
            mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        cv2.drawContours(
            rgb, contours2, -1, tuple(int(x) for x in color) + (230,), 2, cv2.LINE_AA
        )
        textures.append(rgb)
    W, H = 1920, 1080
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])

    def ease(x):
        x = max(0, min(1, x))
        return x * x * (3 - 2 * x)

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(out),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for frame in range(round(seconds * fps)):
            # Phase in beats, independent of clip length. Never let closing overlap opening.
            phase = 4 * frame / max(1, round(seconds * fps) - 1)
            sep = ease((phase - 0.42) / 0.92) * (1 - ease((phase - 2.66) / 0.92))
            tilt = ease((phase - 0.30) / 0.88) * (1 - ease((phase - 2.82) / 0.88))
            im = np.zeros((H, W, 3), np.uint8)
            im[:] = (12, 7, 5)
            # Outer layer is drawn last to preserve front-to-back compositing.
            for i in reversed(range(len(textures))):
                gap = (
                    (i - (len(textures) - 1) / 2)
                    * min(236, 425 / max(1, len(textures) - 1))
                    * sep
                )
                sy = (H - 40) * 0.5 + gap
                sx = W / 2
                top = sy - 410 * (1 - 0.37 * tilt)
                bottom = sy + 410 * (1 - 0.37 * tilt)
                wide = min(840, 410 * w / h)
                skew = 48 * tilt
                if len(textures) == 6:
                    sy = H * 0.5 + (i - 2.5) * 148 * sep
                    top = sy - 444 * (1 - 0.78 * tilt)
                    bottom = 2 * sy - top
                    wide = min(840, 444 * w / h) * (1 - 0.25 * tilt)
                    skew = 91 * tilt
                dst = np.float32(
                    [
                        [sx - wide + skew, top],
                        [sx + wide + skew, top + 20 * tilt],
                        [sx + wide - skew, bottom],
                        [sx - wide - skew, bottom - 20 * tilt],
                    ]
                )
                warp = cv2.warpPerspective(
                    textures[i],
                    cv2.getPerspectiveTransform(src, dst),
                    (W, H),
                    flags=cv2.INTER_LINEAR,
                )
                alpha = warp[:, :, 3:4].astype(np.float32) / 255
                im = (im * (1 - alpha) + warp[:, :, :3] * alpha).astype(np.uint8)
                labelalpha = ease((sep - 0.12) / 0.38)
                if labelalpha > 0.01:
                    color = (77, 179, 255) if i % 2 == 0 else (255, 229, 87)
                    if len(textures) == 6:
                        color = [
                            (255, 176, 87),
                            (248, 221, 115),
                            (202, 237, 131),
                            (136, 242, 202),
                            (99, 206, 255),
                            (101, 130, 255),
                        ][i]
                    col = tuple(int(x * labelalpha) for x in color)
                    y = int(sy)
                    cv2.line(
                        im, (150, y), (int(sx - wide - 50), y), col, 1, cv2.LINE_AA
                    )
                    cv2.putText(
                        im,
                        f"L{len(copper) - i if back_view else i + 1}  {copper[i]}",
                        (156, y - 18),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1.0,
                        col,
                        2,
                        cv2.LINE_AA,
                    )
            glow = cv2.GaussianBlur(im, (0, 0), 9)
            im = cv2.addWeighted(im, 1, glow, 0.17, 0)
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("FFmpeg layer render failed")
    print("Copper layers:", ", ".join(copper), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("board")
    p.add_argument("out")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--seconds", type=float, default=240 / 130)
    p.add_argument("--kicad")
    a = p.parse_args()
    render(a.board, a.out, a.fps, a.seconds, a.kicad)
