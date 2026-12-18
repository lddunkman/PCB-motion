"""Small, board-independent shot plan validator and deterministic cue selection."""

import math
import re
from collections import Counter
from style import BPM


def number(value, name, low, high):
    if (
        type(value) not in (int, float)
        or not low <= value <= high
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number in [{low}, {high}]")
    return value


def validate(plan, fps=60, *, timing=False):
    if (
        not isinstance(plan, dict)
        or not isinstance(plan.get("shots"), list)
        or not plan["shots"]
    ):
        raise ValueError("Expected a JSON object with a nonempty shots array")
    duration = number(plan.get("duration", 36), "duration", 2, 600)
    number(plan.get("hold", 0), "hold", 0, 40)
    for k in ("flow", "copper_hold", "labels"):
        if k in plan and type(plan[k]) is not bool:
            raise ValueError(f"{k} must be true or false")
    if "accelerate_at" in plan:
        number(plan["accelerate_at"], "accelerate_at", 0, 600)
    if "bpm" in plan:
        number(plan["bpm"], "bpm", 1, 1000)
    weights = []
    seen = set()
    for i, shot in enumerate(plan["shots"], 1):
        if (
            not isinstance(shot, dict)
            or not isinstance(shot.get("from"), str)
            or not shot["from"].strip()
        ):
            raise ValueError(f"Shot {i} needs a nonempty from reference")
        for field in ("nets", "also"):
            group = shot.get(field, [])
            if not isinstance(group, list) or (field == "nets" and not group):
                raise ValueError(f"Shot {i}: {field} must be an array of net names")
            for name in group:
                if not isinstance(name, str) or not name.strip():
                    raise ValueError(f"Shot {i}: invalid net")
                if name in seen:
                    raise ValueError(f"Duplicate net in plan: {name}")
                seen.add(name)
        if "label" in shot and not isinstance(shot["label"], str):
            raise ValueError(f"Shot {i}: label must be text")
        weights.append(number(shot.get("weight", 1), f"Shot {i} weight", 0.0001, 1e5))
        number(shot.get("zoom", 4), f"Shot {i} zoom", 0.1, 100)
    if timing:
        unit = 60 / plan["bpm"] if "bpm" in plan else duration * 0.864 / sum(weights)
        if "bpm" in plan and (2 + sum(weights)) * unit > duration * 0.913 + 1e-8:
            raise ValueError(
                "Too many beats. Reduce shot weights or increase duration."
            )
        if min(weights) * unit * fps < 1:
            raise ValueError(
                "A routing shot is shorter than one frame. Merge nets or rebalance weights."
            )
    return plan


def suggest(nets, pads):
    """Use only trace nets with a matching component pad. Leave uncertain labels literal."""
    counts = Counter(name for name in nets if name and name.strip())

    def start_rank(r):
        return (
            0
            if re.match(r"^(J|CN|P)\d", r, re.I)
            else 1
            if re.match(r"^(U|IC)\d", r, re.I)
            else 2,
            r,
        )

    def priority(name):
        s = name.upper().split("/")[-1]
        p = (
            0
            if re.fullmatch(r"V(IN|CC|DD|BUS)|\+?\d+V\d*|PWR", s)
            else 1
            if re.search("SCL|SDA|TX|RX|CLK|MOSI|MISO|DATA", s)
            else 2
        )
        if re.search("GND|VSS", s):
            p = 3
        return p, -counts[name], name

    shots = []
    for name in sorted(counts, key=priority):
        candidates = {
            r
            for r, _ in pads.get(name, [])
            if r and r.strip() and r not in ("?", "@board")
        }
        if not candidates or (shots and priority(name)[0] == 3):
            continue
        origin = min(candidates, key=start_rank)
        shots.append(
            {"from": origin, "nets": [name], "zoom": 2.0 if counts[name] > 8 else 2.5}
        )
        if len(shots) == 8:
            break
    if not shots:
        raise ValueError(
            "No routed net with a named source pad. Check board selection and geometry or use --mode 3d."
        )
    # Two beats for the opening, longer cues up front, a final wide, then four beats of copper.
    for i, shot in enumerate(shots):
        shot["weight"] = 6 if i < 2 else 4 if i < 5 else 3
    beats = math.ceil((2 + sum(s["weight"] for s in shots)) / 0.91)
    return dict(
        duration=max(11, beats) * 60 / BPM,
        bpm=BPM,
        **({"accelerate_at": 14 * 60 / BPM} if len(shots) > 2 else {}),
        hold=4 * 60 / BPM,
        flow=True,
        copper_hold=True,
        shots=shots,
    )
