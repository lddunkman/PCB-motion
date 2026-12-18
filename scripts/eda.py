"""Local PCB animation. Inspect the board, then supply a per-board JSON shot list."""

import argparse, json, heapq, os
from plans import validate, suggest
from pathlib import Path
import sys, cv2 as c, numpy as n, subprocess as sp, math, collections
import sexpdata

ap = argparse.ArgumentParser()
ap.add_argument("board", type=Path)
ap.add_argument("--plan", type=Path)
ap.add_argument("--write-plan", type=Path)
ap.add_argument("--out", type=Path)
ap.add_argument("--audio", type=Path)
ap.add_argument("--fps", type=int, default=60)
ap.add_argument("--back-view", action="store_true")
args = ap.parse_args()
if args.board.name.endswith(".pcb.json"):
    from native_view import layout

    b = layout(json.loads(args.board.read_text(encoding="utf-8")))
else:
    b = sexpdata.loads(args.board.read_text(encoding="utf-8-sig"))
    if str(b[0]) != "kicad_pcb":
        sys.exit("Expected a KiCad PCB.")


def allof(o, k):
    return [i for i in o if isinstance(i, list) and str(i[0]) == k]


def g(o, k, d=[]):
    return next(iter(allof(o, k)), [None] + d)[1:]


F = allof(b, "footprint")
S = allof(b, "segment")


def rot(a):
    a = math.radians(a)
    return n.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])


def xy(o, k):
    return n.array(g(o, k)[:2], float)


F += allof(b, "module")
names = {r[1]: r[2] for r in allof(b, "net") if len(r) > 2}


def net(o):
    a = g(o, "net", [""])
    return str(names.get(a[0], a[0]))


def ref(f):
    for x in allof(f, "property"):
        if x[1] == "Reference":
            return str(x[2])
    return next(
        (str(x[2]) for x in allof(f, "fp_text") if str(x[1]) == "reference"), "?"
    )


V = allof(b, "via")
pads = collections.defaultdict(list)
for f in F:
    a = xy(f, "at")
    R = rot((g(f, "at") + [0])[2])
    for pad in allof(f, "pad"):
        pads[net(pad)].append((ref(f), a + R @ xy(pad, "at")))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
S = [s for s in S if math.dist(xy(s, "start"), xy(s, "end")) > 1e-7]
if args.write_plan:
    plan = suggest(map(net, S), pads)
    args.write_plan.parent.mkdir(exist_ok=True, parents=True)
    with args.write_plan.open("x", encoding="utf-8") as fp:
        json.dump(plan, fp, ensure_ascii=False, indent=2)
    print("Generated", args.write_plan, flush=True)
    sys.exit()
if not args.plan:
    print(
        len(F),
        "parts",
        len(S),
        "straight segments",
        len(V),
        "vias",
        len(allof(b, "arc")),
        "unrendered trace arcs",
    )
    print("Layers", collections.Counter(g(s, "layer")[0] for s in S))
    for f in sorted(F, key=ref):
        print(
            ref(f),
            str(f[1]),
            *g(f, "at")[:2],
            ", ".join(sorted(set(net(q) for q in allof(f, "pad") if net(q)))),
        )
    for name, count in collections.Counter(net(s) for s in S).most_common():
        print(repr(name), count, "segments", sum(net(v) == name for v in V), "vias")
    sys.exit()
plan = validate(
    json.loads(args.plan.read_text(encoding="utf-8-sig")), args.fps, timing=True
)
if not args.out or args.out.exists():
    sys.exit("Choose an unused --out path")
if args.out.suffix.lower() not in [".jpg", ".png", ".mp4"]:
    sys.exit("Use png, jpg or mp4")
if not S:
    sys.exit("No straight tracks. Inspect board geometry before rendering.")
edges = []
for x in allof(b, "gr_line") + allof(b, "gr_arc"):
    if g(x, "layer")[0] != "Edge.Cuts":
        continue
    a, z = xy(x, "start"), xy(x, "end")
    if g(x, "mid"):
        m = xy(x, "mid")
        A = n.array([m - a, z - a])
        h = a + n.linalg.solve(2 * A, (A * A).sum(1))
        ang = n.unwrap([math.atan2(*(p - h)[::-1]) for p in (a, m, z)])
        edges.append(
            n.array(
                [
                    h + n.linalg.norm(a - h) * n.array([math.cos(t), math.sin(t)])
                    for t in n.linspace(ang[0], ang[-1], 32)
                ]
            )
        )
    else:
        edges.append(n.array([a, z]))

for r in allof(b, "gr_rect"):
    if g(r, "layer")[0] == "Edge.Cuts":
        (x, y), (u, w) = xy(r, "start"), xy(r, "end")
        edges.append(n.array([[x, y], [x, w], [u, w], [u, y], [x, y]]))
for r in allof(b, "gr_circle"):
    if g(r, "layer")[0] == "Edge.Cuts":
        a = xy(r, "center")
        rad = n.linalg.norm(xy(r, "end") - a)
        edges.append(
            a
            + rad
            * n.array(
                [[math.cos(t), math.sin(t)] for t in n.linspace(0, math.tau, 181)]
            )
        )
for r in allof(b, "gr_poly"):
    if g(r, "layer")[0] == "Edge.Cuts":
        q = n.array([x[1:3] for x in allof(g(r, "pts"), "xy")])
        if len(q):
            edges.append(n.vstack((q, q[0])))
if not edges:
    sys.exit("No supported Edge.Cuts outline. Inspect and adapt.")
pts = n.vstack(edges)
if not n.isfinite(pts).all() or n.ptp(pts, axis=0).min() < 1e-5:
    sys.exit("Invalid or zero-area board outline")
C = (pts.max(0) + pts.min(0)) / 2
scale = min(n.array([1780, 940]) / n.ptp(pts, axis=0))
red = (52, 44, 223) if plan.get("flow") else (57, 39, 245)
blue = (237, 102, 34) if plan.get("flow") else (255, 106, 42)
gold = (60, 218, 255)
white = (229, 242, 255)
parts = []
for f in F:
    a = xy(f, "at")
    R = rot((g(f, "at") + [0])[2])
    items = []
    for x in allof(f, "fp_line"):
        if "Silk" in g(x, "layer")[0]:
            items.append(
                (n.array([a + R @ xy(x, k) for k in ["start", "end"]]), gold, 0.115)
            )
    for x in allof(f, "pad"):
        p = a + R @ xy(x, "at")
        w, h = xy(x, "size") / 2
        q = (
            n.array([[w, h], [-w, h], [-w, -h], [w, -h]])
            if str(x[3]) not in ["circle", "oval"]
            else n.array(
                [[w * math.cos(t), h * math.sin(t)] for t in n.linspace(0, 6.283, 24)]
            )
        )
        items.append(
            (
                p + q @ rot((g(x, "at") + [0])[2]).T,
                blue if "B.Cu" in g(x, "layers") else red,
                0,
            )
        )
        if g(x, "drill") and isinstance(g(x, "drill")[0], (int, float)):
            items.append((p, (14, 9, 6), g(x, "drill")[0] / 2))
    parts.append(items)


def ease(x):
    x = min(1, max(0, x))
    return x * x * (3 - 2 * x)


def key(p):
    return tuple(n.round(p, 4))


plated = {(net(v), key(xy(v, "at"))) for v in V}
wave = {}
routes = []
seen = set()
arrival = collections.defaultdict(list)


def cue(names, t, d, x, y, hero=False, stagger=0.04):
    for i, name in enumerate(names):
        if name in seen:
            sys.exit(f"Duplicate net in plan: {name}")
        seen.add(name)
        adj = collections.defaultdict(list)
        lines = []
        for s in S:
            if net(s) != name:
                continue
            layer = g(s, "layer")[0]
            a = xy(s, "start")
            z = xy(s, "end")

            def node(p):
                return (key(p), "" if (name, key(p)) in plated else layer)

            u, v = node(a), node(z)
            length = n.linalg.norm(a - z)
            adj[u].append((v, length))
            adj[v].append((u, length))
            lines.append(
                (
                    u,
                    v,
                    a,
                    z,
                    g(s, "width")[0],
                    {"F.Cu": red, "B.Cu": blue}.get(layer, (159, 191, 49)),
                )
            )
        if not lines:
            sys.exit(f"No straight segments for {name}")
        dist = {}
        while len(dist) < len(adj):
            start = min(
                (p for p in adj if p not in dist), key=lambda p: math.dist(p[0], (x, y))
            )
            q = [(math.dist(start[0], (x, y)), start)]
            while q:
                cost, u = heapq.heappop(q)
                if u in dist:
                    continue
                dist[u] = cost
                for v, L in adj[u]:
                    if v not in dist:
                        heapq.heappush(q, (cost + L, v))
        lo = min(dist.values())
        hi = max(dist.values())
        for u, v, a, z, w, col in lines:
            if dist[u] > dist[v]:
                u, v, a, z = v, u, z, a

            def stamp(node):
                return t + i * stagger + d * (dist[node] - lo) / max(hi - lo, 0.001)

            t0 = stamp(u)
            t1 = max(t0 + 0.012, stamp(v))
            wave[id(a), id(z)] = (dist[u] - lo, float(n.linalg.norm(z - a)), t, t + d)
            routes.append((t0, t1, a, z, w, col, hero, name))
            arrival[name, key(a)].append(t0)
            arrival[name, key(z)].append(t1)


shots = plan["shots"]
if not shots:
    sys.exit("Empty shot list")
duration = float(plan.get("duration", 36))
fps = args.fps
if not 2 <= duration <= 600 or fps not in (24, 25, 30, 50, 60):
    sys.exit("Check duration or FPS")
hold = float(plan.get("hold", 0))
out_t = n.arange(round((duration + hold) * fps)) / fps
weights = n.array([float(sh.get("weight", 1)) for sh in shots])
if min(weights) <= 0:
    sys.exit("Weights must be positive")
ends = duration * (0.04 + 0.864 * n.r_[0, n.cumsum(weights) / weights.sum()])
if plan.get("bpm"):
    ends = (2 + n.r_[0, n.cumsum(weights)]) * 60 / float(plan["bpm"])
    if not 0 < ends[-1] <= duration * 0.913 + 1e-8:
        sys.exit("Check bpm and shot beat counts")
drop = plan.get("accelerate_at", 1e6)
labels = []
planes = []
intervals = []
startmap = {}


def addtime(refname, t):
    startmap[refname] = min(t, startmap.get(refname, duration))


for sh, t, end in zip(shots, ends, ends[1:]):
    d = end - t
    src = sh["from"]
    group = sh["nets"]
    if not group:
        sys.exit("No nets in shot")
    roots = []
    for name in group:
        pts0 = [a for r, a in pads[name] if r == src]
        if not pts0:
            sys.exit(f"No pad for {src} on {name}")
        roots.append(pts0[0])
        addtime(src, t)
        lead, span = (0.22, 0.64) if t < drop - 0.001 else (0.0, 0.84)
        cue([name], t + lead * d, span * d, *pts0[0], True)
    for name in sh.get("also", []):
        cue([name], t + 0.32 * d, 0.58 * d, *roots[0])
    intervals.append((t, end, group, n.mean(roots, axis=0), float(sh.get("zoom", 4))))
    if plan.get("labels", True):
        labels.append((t + 0.1 * d, end - 0.03 * d, src, sh.get("label", group[0])))
    for z in allof(b, "zone"):
        if net(z) in group and str(g(z, "layer", [""])[0]).startswith("In"):
            for poly in allof(z, "filled_polygon"):
                q = n.array([pt[1:3] for pt in allof(g(poly, "pts"), "xy")])
                if len(q) > 2:
                    planes.append((t + 0.25 * d, t + 0.94 * d, q))
# Arrange context copper near a featured circuit or during the closing wide.
featured = set(seen)
centers = [
    n.mean([xy(line, "start") for line in S if net(line) in ns], axis=0)
    for t, e, ns, src, zoom in intervals
]
for name in sorted(set(map(net, S)) - seen):
    a = next(xy(s, "start") for s in S if net(s) == name)
    cue([name], duration * 0.912, duration * 0.05, *a)
# Reveal secondary branches when the nearest circuit is on screen.
arrival.clear()
for j, (s, e, a, z, w, col, hero, name) in enumerate(routes):
    if name not in featured:
        mid = (a + z) / 2
        dist, idx = min(
            (math.dist(center, mid), idx) for idx, center in enumerate(centers)
        )
        left, right, _, root, zoom = intervals[idx]
        if dist * scale * zoom < 1150:
            offset = (s / duration - 0.912) / 0.05
            s = left + (right - left) * (0.35 + 0.40 * offset)
            e = s + min((right - left) * 0.14, max(0.07, math.dist(a, z) * scale / 680))
            routes[j] = (s, e, a, z, w, col, hero, name)
    arrival[name, key(a)].append(s)
    arrival[name, key(z)].append(e)
    for r, pad in pads[name]:
        if math.dist(a, pad) < 0.02 or math.dist(z, pad) < 0.02:
            addtime(r, max(0.03 * duration, s - 0.013 * duration))
for j, f in enumerate(F):
    a = xy(f, "at")
    dist, idx = min((math.dist(center, a), idx) for idx, center in enumerate(centers))
    left, right, _, root, zoom = intervals[idx]
    if dist * scale * zoom < 1050:
        addtime(
            ref(f),
            left + (right - left) * (0.12 + 0.28 * min(1, dist * scale * zoom / 1050)),
        )
    addtime(ref(f), duration * (0.895 + 0.055 * j / max(1, len(F))))
parts2 = [(startmap[ref(f)], items) for f, items in zip(F, parts)]
vias = []
events = []
for q in V:
    p = xy(q, "at")
    hit = arrival[net(q), key(p)]
    t = min(hit) if hit else duration * 0.95
    vias.append((t, p, g(q, "size")[0], g(q, "drill")[0]))
    if t < duration * 0.87:
        events.append(t)
# Invert a smooth time warp. Spend longer near vias and pad arrivals.
fine = n.linspace(0, duration, int(duration * 240) + 1)
mapped = fine.copy()
for t, e, ns, source, zoom in intervals:
    idx = (fine >= t) & (fine <= e)
    u = (fine[idx] - t) / (e - t)
    slow = (
        0.64
        + 1.0 * n.exp(-(((u - 0.23) / 0.08) ** 2))
        + 1.35 * n.exp(-(((u - 0.85) / 0.095) ** 2))
    )
    bumps = n.zeros_like(u)
    for event in events:
        if t < event < e:
            bumps = n.maximum(
                bumps, n.exp(-(((u - (event - t) / (e - t)) / 0.05) ** 2))
            )
    w = n.cumsum(slow + 1.55 * bumps)
    if len(w) < 2:
        continue
    mapped[idx] = t + (e - t) * (w - w[0]) / (w[-1] - w[0])
clock = n.interp(out_t, mapped, fine)
camera = n.tile(n.r_[C, 1.0], (len(clock), 1))
targets = [None] * len(clock)
prev = n.r_[C, 1.0]
for t, e, ns, start, mag in intervals:
    hero = [r for r in routes if r[-1] in ns]
    last = start
    frame_ids = n.where((clock >= t) & (clock < e))[0]
    if not len(frame_ids):
        sys.exit("Shot is shorter than a frame after timing adjustment. Merge shots.")
    for i in frame_ids:
        now = clock[i]
        u = (now - t) / (e - t)
        tips = [
            a + (z - a) * (now - s) / (end - s)
            for s, end, a, z, *_ in hero
            if s <= now < end
        ]
        if tips:
            last = (n.max(tips, axis=0) + n.min(tips, axis=0)) / 2
            targets[i] = n.array(tips)
        f = ease(u / 0.215)
        camera[i, :2] = prev[:2] + (last - prev[:2]) * f
        camera[i, 2] = prev[2] + (mag - prev[2]) * f
    prev = camera[i]
for i in n.where(clock >= ends[-1])[0]:
    f = ease((clock[i] / duration - 0.904) / 0.063)
    camera[i, :2] = prev[:2] + (C - prev[:2]) * f
    camera[i, 2] = 1 + (prev[2] - 1) * (1 - f) ** 2


def blur(a, sec):
    r = max(1, round(fps * sec))
    u = n.arange(-3 * r, 3 * r + 1)
    w = n.exp(-0.5 * (u / r) ** 2)
    return n.stack(
        [n.convolve(n.pad(v, 3 * r, mode="edge"), w / w.sum(), "valid") for v in a.T], 1
    )


flow = plan.get("flow", False)
if flow:
    # Keep the board stable while the active signal moves across each group.
    for t, e, ns, start, mag in intervals:
        idx = (clock >= t) & (clock < e)
        q = n.array([p for r in routes if r[-1] in ns for p in r[2:4]])
        middle = (q.min(0) + q.max(0)) / 2
        camera[idx, :2] = middle * 0.73 + camera[idx, :2] * 0.27
        camera[idx, 2] = min(mag, 2.35)
    # Ease in from the opening wide and hold the registered copper view at the end.
    camera[clock >= ends[-1]] = n.r_[C, 0.96]
    fast = blur(camera, 0.47)
    camera = blur(camera, 0.70)
    mix = n.clip((out_t - drop + 0.15) / 0.6, 0, 1)[:, None]
    camera += (fast - camera) * mix * mix * (3 - 2 * mix)
else:
    camera = blur(camera, min(0.15, duration * 0.012))
for i, tips in enumerate(targets):
    if tips is not None:
        camera[i, 2] = min(
            camera[i, 2],
            1 / max(0.001, n.max(abs(tips - camera[i, :2]) * scale / [800, 385])),
        )
r = max(1, round(fps * 0.16))
camera[:, 2] = blur(
    n.array([[camera[max(0, i - r) : i + r + 1, 2].min()] for i in range(len(clock))]),
    0.075,
)[:, 0]
if flow:
    camera[:, 2] = blur(camera[:, 2:3], 0.54)[:, 0]
    # A single scale correction avoids a zoom twitch at every branch.
    peak = max(
        [
            n.max(abs(q - camera[i, :2]) * scale * camera[i, 2] / [874, 445])
            for i, q in enumerate(targets)
            if q is not None
        ]
        + [1]
    )
    camera[:, 2] /= peak
    for i in n.where(clock >= ends[-1])[0]:
        w = ease((clock[i] - ends[-1]) / (duration - ends[-1]))
        camera[i] = camera[i] * (1 - w) + n.r_[C, 0.96] * w
miss = sum(
    1
    for i, tips in enumerate(targets)
    if tips is not None
    and n.max(abs(tips - camera[i, :2]) * scale * camera[i, 2] / [930, 480]) > 1
)
print(
    len(routes), "segments", len(vias), "vias", miss, "frames with clipped tracked tips"
)


def report():
    delta = (
        n.linalg.norm(n.diff(camera[:, :2], axis=0), axis=1)
        * camera[1:, 2]
        * scale
        * fps
    )
    zoom = n.abs(n.diff(n.log(camera[:, 2]))) * fps
    print(
        "px/s",
        n.percentile(delta, [50, 90, 99, 100]),
        "zoom/s",
        n.percentile(zoom, [90, 99, 100]),
        "worst sec",
        delta.argmax() / fps,
    )


report()
if flow:
    print("peak correction", peak, "zoom range", camera[:, 2].min(), camera[:, 2].max())

from PIL import Image, ImageFont, ImageDraw


def caption(a, b):
    img = Image.new("RGB", (760, 66), (7, 11, 18))
    draw = ImageDraw.Draw(img)
    preferred = os.environ.get("PCB_MOTION_FONT")
    fonts = (
        [preferred]
        if preferred
        else [
            str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / f)
            for f in (
                ["msyh.ttc", "consolab.ttf"]
                if not (a + b).isascii()
                else ["consolab.ttf", "msyh.ttc"]
            )
        ]
        + ["DejaVuSansMono-Bold.ttf"]
    )
    for filename in fonts:
        try:
            font = ImageFont.truetype(filename, 32)
            break
        except OSError:
            if preferred:
                raise ValueError("Cannot load PCB_MOTION_FONT")
    else:
        font = ImageFont.load_default(size=32)

    def fit(text, limit):
        text = " ".join(text.split())
        if len(text) < 100 and draw.textlength(text, font=font) <= limit:
            return text
        text = text[:100]
        while text and draw.textlength(text + "...", font=font) > limit:
            text = text[:-1]
        return text + "..."

    a = fit(a, 230)
    b = fit(b, 650 - draw.textlength(a, font=font))
    draw.text((20, 15), a, (242, 246, 255), font=font)
    x = round(draw.textlength(a, font=font)) + 45
    draw.line((x, 17, x, 48), (80, 90, 105), 2)
    draw.text((x + 21, 15), b, (255, 202, 99), font=font)
    return n.array(img)[:, : int(x + draw.textlength(b, font=font) + 44), ::-1].copy()


cards = [(s, e, caption(a, b)) for s, e, a, b in labels]
routes.sort(key=lambda r: r[5] == red)
bg = n.zeros((1080, 1920, 3), n.uint8)
bg[:] = (13, 8, 5)


def pulse(im, u, v, length, lim, origin, tau, gain, width, col):
    # Repeat a tapered highlight in physical arc length, carrying phase across vias.
    if length < 0.0001 or lim <= 0 or gain < 0.015:
        return
    period = 16.0
    head = (tau * 13.0 - origin) % period
    dx = (int(v[0]) - int(u[0])) / lim
    dy = (int(v[1]) - int(u[1])) / lim
    tone = (238, 248, 255) if col == red else (255, 255, 218)
    while head < lim + 6.8:
        lo = max(0.0, head - 6.8)
        hi = min(lim, head + 0.55)
        if hi > lo:
            m = max(1, math.ceil((hi - lo) / 0.36))
            step = (hi - lo) / m
            a = (round(u[0] + dx * lo), round(u[1] + dy * lo))
            for j in range(m):
                at = lo + (j + 1) * step
                q = (round(u[0] + dx * at), round(u[1] + dy * at))
                gap = head - at + 0.5 * step
                k = gain * math.exp(-abs(gap) / (2.65 if gap > 0 else 0.36))
                light = tuple(round(h + (l - h) * k) for h, l in zip(col, tone))
                c.line(im, a, q, light, max(2, round(width * 0.60)), 16)
                a = q
        head += period


def frame(i):
    t = clock[i]
    center = camera[i, :2]
    k = scale * camera[i, 2]
    off = n.array([960, 540]) - k * center
    im = bg.copy()

    def pt(p):
        return tuple(n.int32(p * k + off + 0.5))

    def dot(p, r, col):
        c.circle(im, pt(p), max(1, round(r * k)), col, -1, 16)

    for p in edges:
        q = p
        fade = 0.25 + 0.75 * ease(t / min(0.65, duration * 0.04))
        c.polylines(
            im,
            [n.int32(q * k + off)],
            False,
            tuple(round(x * fade) for x in (180, 66, 161)),
            max(2, round(0.08 * k)),
            16,
        )
    for s, e, q in planes:
        if s < t < e:
            f = ease((t - s) / 0.52) * ease((e - t) / 0.48)
            poly = n.int32(q * k + off)
            c.fillPoly(im, [poly], (13 + 42 * f, 8 + 36 * f, 5 + 3 * f), 16)
            c.polylines(im, [poly], True, (13 + 87 * f, 8 + 76 * f, 5 + 6 * f), 2, 16)
    tips = []
    for s, e, a, z, w, col, hero, name in routes:
        if s > t:
            continue
        p = z if t >= e else a + (z - a) * (t - s) / (e - s)
        u, v = pt(a), pt(p)
        thick = max(2, round(w * k))
        if flow:
            if (
                max(u[0], v[0]) < -thick
                or min(u[0], v[0]) > 1920 + thick
                or max(u[1], v[1]) < -thick
                or min(u[1], v[1]) > 1080 + thick
            ):
                continue
            edge = tuple(round(h * 0.46) for h in col)
            c.line(im, u, v, edge, thick + 2, 16)
            c.line(im, u, v, col, thick, 16)
            inner = tuple(min(255, h + g) for h, g in zip(col, (22, 21, 19)))
            c.line(im, u, v, inner, max(1, round(thick * 0.52)), 16)
            origin, length, start, end = wave[id(a), id(z)]
            if name in featured:
                gain = (1 if hero else 0.69) * (
                    0.39 + 0.61 * ease((end + 3.0 - t) / 2.5)
                )
                gain *= ease((duration + hold - out_t[i]) / max(hold, 0.5))
                pulse(
                    im,
                    u,
                    v,
                    length,
                    length * min(1, (t - s) / (e - s)),
                    origin,
                    out_t[i] - start + 0.78 * max(0, out_t[i] - drop),
                    gain,
                    thick,
                    inner,
                )
            if hero and t < e:
                tips.append((v, col))
            continue
        c.line(im, u, v, col, thick, 16)
        if hero and t < e:
            c.line(
                im,
                u,
                v,
                tuple(min(255, h + 55) for h in col),
                max(1, round(thick * 0.54)),
                16,
            )
            tips.append((v, col))
    for s, items in parts2:
        if t < s:
            continue
        fade = ease((t - s) / 0.29)
        for p, col, w in items:
            if fade < 1:
                col = tuple(int(v * fade) for v in col)
            if p.ndim == 1:
                dot(p, w, col)
            elif w:
                c.polylines(
                    im,
                    [n.int32(p * k + off + 0.5)],
                    False,
                    col,
                    max(1, round(w * k)),
                    16,
                )
            else:
                c.fillConvexPoly(im, n.int32(p * k + off + 0.5), col, 16)
    for at, p, w, d in vias:
        if t < at:
            continue
        dot(p, w / 2, (215, 225, 241))
        dot(p, d / 2, (18, 10, 8))
        if t - at < 0.35 and camera[i, 2] > 3.5:
            f = (t - at) / 0.35
            c.circle(
                im,
                pt(p),
                round(w * k / 2 + 16 * f),
                tuple(int(v * (1 - f)) for v in white),
                1,
                16,
            )
    for v, col in tips:
        r = max(4, int(0.11 * k)) if flow else max(5, int(0.115 * k))
        c.circle(im, v, r + (2 if flow else 4), col, -1, 16)
        c.circle(im, v, r, white, -1, 16)
    glow = c.GaussianBlur(
        c.resize(im, (480, 270), interpolation=c.INTER_AREA), (11, 11), 2.7
    )
    im = c.addWeighted(im, 1, c.resize(glow, (1920, 1080)), 0.28 if flow else 0.39, 0)
    if args.back_view:
        im = c.flip(im, 1)
    for s, e, card in cards:
        if s < t < e:
            f = ease((t - s) / 0.15) * ease((e - t) / 0.15)
            roi = im[966:1032, 52 : 52 + card.shape[1]]
            c.addWeighted(roi, 1 - f * 0.95, card, f, 0, dst=roi)
    return im


if args.out.suffix.lower() != ".mp4":
    sample = [t + (e - t) * u for t, e, *_ in intervals for u in (0.26, 0.56, 0.83)]
    sample += [duration * 0.96, duration * 0.99, duration * 0.999]
    imgs = [
        c.resize(
            frame(min(len(clock) - 1, n.searchsorted(clock, t))),
            (384, 216),
            interpolation=c.INTER_AREA,
        )
        for t in sample
    ]
    sheet = n.vstack([n.hstack(imgs[j : j + 3]) for j in range(0, len(imgs), 3)])
    c.imencode(args.out.suffix, sheet)[1].tofile(str(args.out))
else:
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
        "1920x1080",
        "-r",
        str(fps),
        "-i",
        "-",
    ]
    if args.audio:
        cmd += [
            "-stream_loop",
            "-1",
            "-i",
            str(args.audio),
            "-map",
            "0:v",
            "-map",
            "1:a:0",
            "-af",
            f"afade=t=out:st={duration - 1}:d=1",
            "-c:a",
            "aac",
        ]
    cmd += [
        "-t",
        str(duration + hold),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "15",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(args.out),
    ]
    with sp.Popen(cmd, stdin=sp.PIPE) as proc:
        for i in range(len(clock)):
            proc.stdin.write(frame(i))
        proc.stdin.close()
        sys.exit(proc.wait())
