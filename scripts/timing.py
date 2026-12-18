"""Frame budgets for a complete PCB film including its end card."""

from copy import deepcopy
from math import floor

LIMIT = 40


def budget(fps, eda, trace=0, dual=False, card=0, flow=False, copper_hold=False):
    """Use actual frame counts. The optional layer insert replaces existing frames."""
    extra = round(18 * 60 / 130 * fps) if dual else 0
    fixed = trace + extra + card
    room = LIMIT * fps - fixed

    def overlap(n):
        if not (trace and n):
            return 0
        if flow:
            return round(4 * 60 / 130 * fps)
        return round(min(60 / 130 * fps, n * 0.047))

    # With copper hold, cloned head frames fully offset the crossfade.
    def net(n):
        return n if flow and copper_hold else n - overlap(n)

    if room < 0:
        raise ValueError("3D and end card alone exceed 40 s. Shorten the end card.")
    n = min(eda, room + overlap(eda))
    while n and net(n) > room:
        n -= 1
    if eda and n < min(eda, 2 * fps + (overlap(n) if flow else 0)):
        raise ValueError(
            "Not enough time for routing within 40 s. Shorten the end card."
        )
    return n, overlap(n), fixed + net(n)


def fit_plan(plan, fps, trace=0, dual=False, card=0, flow=False):
    """Keep local timing if it fits. Otherwise reallocate only the routing shots."""
    p = deepcopy(plan)
    hold = float(p.get("hold", 0))
    old = float(p.get("duration", 36))
    frames = round((old + hold) * fps)
    n, _, total = budget(
        fps, frames, trace, dual, card, flow, p.get("copper_hold", False)
    )
    print(
        f"Frame budget: layout {n}, full film {total}/{LIMIT * fps} at {fps} fps",
        flush=True,
    )
    if n == frames:
        return p
    duration = n / fps - hold
    if duration < 2:
        raise ValueError("Shorten the hold or end card to fit 40 s")
    p["duration"] = duration
    if p.get("bpm"):
        beat = 60 / float(p["bpm"])
        weights = [float(s.get("weight", 1)) for s in p["shots"]]
        if not weights or min(weights) <= 0:
            raise ValueError("Expected positive shot weights")
        available = duration * 0.913 / beat - 2
        if available <= 0:
            raise ValueError("Insufficient beat budget")
        if sum(weights) > available:
            # Quantize to half-beats where possible and keep every cue.
            ticks = floor(2 * available)
            if ticks >= len(weights):
                target = [ticks * w / sum(weights) for w in weights]
                values = [1] * len(weights)
                for _ in range(ticks - len(weights)):
                    j = max(range(len(weights)), key=lambda i: target[i] - values[i])
                    values[j] += 1
                values = [x / 2 for x in values]
            else:
                values = [w * available * 0.999 / sum(weights) for w in weights]
            for s, w in zip(p["shots"], values):
                s["weight"] = w
            if "accelerate_at" in p:
                old_cues = [(2 + sum(weights[:i])) * beat for i in range(len(weights))]
                i = min(
                    range(len(weights)),
                    key=lambda i: abs(old_cues[i] - p["accelerate_at"]),
                )
                if abs(old_cues[i] - p["accelerate_at"]) < 0.01:
                    p["accelerate_at"] = (2 + sum(values[:i])) * beat
                else:
                    p["accelerate_at"] *= duration / old
    elif "accelerate_at" in p:
        p["accelerate_at"] *= duration / old
    return p
