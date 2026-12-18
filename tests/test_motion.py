"""Offline regressions for native assembly and the film frame budget."""

from pathlib import Path
import copy
import json
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import live
import native
import plans
import sides
import timing

DEMO = ROOT / "examples/demo.epro"


def make_board(front=1, back=6):
    fps = []
    rows = []
    stats = {}
    for side, count in [(1, front), (2, back)]:
        for i in range(count):
            ref = f"U{side}" if not i else f"R{side}{i}"
            fps.append(
                dict(ref=ref, layer="F.Cu" if side == 1 else "B.Cu", padRefs=["a", "b"])
            )
            rows.append([ref, 0, 0, 0, side, None])
            stats[ref] = {"side": side}
    return {"footprints": fps}, rows, stats


class Assembly(unittest.TestCase):
    def test_six_back_parts_go_first(self):
        shots = sides.plan_sides(*make_board())
        self.assertEqual(
            [(x["face"], x["hero"]) for x in shots], [("B.Cu", "U2"), ("F.Cu", "U1")]
        )

    def test_five_back_parts_skipped(self):
        data = make_board(back=5)
        shots = sides.plan_sides(*data)
        self.assertEqual(len(shots), 1)
        self.assertEqual(len(shots[0]["skippedBack"]), 5)
        self.assertEqual(shots[0]["face"], "F.Cu")
        self.assertEqual(len(sides.plan_sides(*data, back_min=1)), 2)

    def test_only_back_is_preserved(self):
        self.assertEqual(sides.plan_sides(*make_board(0, 1))[0]["face"], "B.Cu")
        self.assertEqual(len(sides.plan_sides(*make_board(1, 0))), 1)

    def test_user_overrides(self):
        self.assertEqual(sides.plan_sides(*make_board(), hero="U1")[0]["side"], 1)
        self.assertEqual(sides.plan_sides(*make_board(), other="U2")[0]["side"], 1)
        self.assertEqual(len(sides.plan_sides(*make_board(back=1), other="U2")), 2)
        self.assertEqual(len(sides.plan_sides(*make_board(back=1), hero="U2")), 2)
        with self.assertRaises(ValueError):
            sides.plan_sides(*make_board(), hero="U1", other="U1")

    def test_dnp_and_non_parts(self):
        data = make_board()
        data[0]["footprints"][-1]["dnp"] = True
        self.assertEqual(len(sides.plan_sides(*data)), 1)
        for ref in ("TP1", "H1", "FID1", "LOGO", "#3", "MH1", "REF1"):
            self.assertFalse(sides.mounted(dict(ref=ref, padRefs=["pad"]), {}))
        self.assertFalse(sides.mounted({"ref": "U3", "padRefs": []}, {}))

    def test_missing_model_still_counts(self):
        data = make_board()
        data[2].pop("R25")
        self.assertEqual(sides.plan_sides(*data)[0]["missingSTEP"], ["R25"])
        with self.assertRaisesRegex(ValueError, "no usable STEP"):
            sides.plan_sides(*data[:2], {"U1": {"side": 1}})

    def test_wrong_side_duplicates_and_threshold(self):
        data = make_board()
        for bad in (0, -1, False, 1.5):
            with self.assertRaises(ValueError):
                sides.plan_sides(*data, back_min=bad)
        data[2]["U1"]["side"] = 2
        with self.assertRaisesRegex(ValueError, "disagree"):
            sides.plan_sides(*data)
        data[1].append(data[1][0])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            sides.plan_sides(*data)


class Timing(unittest.TestCase):
    def test_cap_40s_including_card_and_turn(self):
        for fps in (30, 60):
            trace = round(30 * 60 / 130 * fps)
            card = round(3.7 * fps)
            for dual in (False, True):
                for copper in (False, True):
                    frames, blend, total = timing.budget(
                        fps, 55 * fps, trace, dual, card, True, copper
                    )
                    self.assertEqual(total, 40 * fps)
                    self.assertEqual(
                        total,
                        frames
                        + trace
                        + card
                        + (round(18 * 60 / 130 * fps) if dual else 0)
                        - (0 if copper else blend),
                    )

    def test_retime_not_mutating_user_plan(self):
        original = json.loads((ROOT / "examples/plan.json").read_text())
        original.update(duration=36, bpm=130, accelerate_at=120 / 130)
        for shot in original["shots"]:
            shot["weight"] = 12
        saved = copy.deepcopy(original)
        fitted = timing.fit_plan(original, 60, 831, True, 222, True)
        self.assertEqual(saved, original)
        self.assertEqual(
            round((fitted["duration"] + fitted["hold"]) * 60) + 831 + 498 + 222, 2400
        )
        plans.validate(fitted, 60, timing=True)
        self.assertLess(sum(s["weight"] for s in fitted["shots"]), 48)

    def test_short_film_never_stretched(self):
        self.assertEqual(timing.budget(60, 300), (300, 0, 300))
        with self.assertRaisesRegex(ValueError, "40 s"):
            timing.budget(60, 300, 831, True, 1800)

    def test_bad_shots(self):
        for item in (
            {"nets": "CLK"},
            {"weight": 0},
            {"zoom": float("inf")},
            {"also": ["CLK"]},
            {"nets": []},
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plans.validate({"shots": [{"from": "U1", "nets": ["CLK"], **item}]})
        for item in (
            {"hold": -1},
            {"bpm": 0},
            {"flow": "yes"},
            {"duration": float("nan")},
            {"duration": 2, "bpm": 60},
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plans.validate(
                    {"shots": [{"from": "U1", "nets": ["CLK"]}], **item}, timing=True
                )

    def test_auto_plan_and_default_card_fit(self):
        from style import end_card

        card, seconds = end_card()
        self.assertTrue(card.exists())
        self.assertEqual(seconds, 2.15)
        for fps in (30, 60):
            for count in range(1, 9):
                pads = {f"NET{i}": [("U1", None)] for i in range(count)}
                draft = plans.suggest(pads, pads)
                self.assertEqual(draft["bpm"], 130)
                plans.validate(draft, fps, timing=True)
                first = round(30 * 60 / 130 * fps)
                closing = round(seconds * fps)
                p = timing.fit_plan(draft, fps, first, True, closing, True)
                plans.validate(p, fps, timing=True)
                frames = (
                    round((p["duration"] + p["hold"]) * fps)
                    + first
                    + round(18 * 60 / 130 * fps)
                    + closing
                )
                self.assertLessEqual(frames, 40 * fps)
                if count == 8:
                    self.assertEqual(frames, 40 * fps)

    def test_no_routed_pad(self):
        with self.assertRaisesRegex(ValueError, "No routed net"):
            plans.suggest(["SDA"], {"CLK": [("U1", 0)]})


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_example(self):
        b = native.read(DEMO, "orbit")
        self.assertEqual(
            (
                len(b["footprints"]),
                b["stats"]["pads"],
                b["stats"]["traces"],
                b["stats"]["vias"],
            ),
            (20, 96, 168, 32),
        )
        self.assertEqual([x["layer"] for x in b["footprints"]].count("B.Cu"), 9)
        self.assertEqual(b["bbox"]["max"]["x"], 40)
        self.assertEqual(b["warnings"], [])

    def test_multi_board_ambiguous_names(self):
        zpath = self.path / "multi.epro"
        with zipfile.ZipFile(DEMO) as origin, zipfile.ZipFile(zpath, "w") as new:
            for name in origin.namelist():
                if name != "project.json":
                    new.writestr(name, origin.read(name))
            new.writestr("PCB/alt.epcb", origin.read("PCB/demo.epcb"))
            new.writestr(
                "project.json", json.dumps({"pcbs": {"demo": "主板", "alt": "主板"}})
            )
        for selection in (None, "主板", "missing"):
            with self.assertRaisesRegex(ValueError, "alt.epcb"):
                native.read(zpath, selection)
        self.assertEqual(native.read(zpath, "alt")["source"]["boardName"], "alt")
        self.assertEqual(
            native.read(zpath, "PCB/demo.epcb")["source"]["boardName"], "demo"
        )

    def test_changed_placement_does_not_match(self):
        b = native.read(DEMO)
        rows = [
            [
                f["ref"],
                f["pos"]["x"] / native.MM,
                -f["pos"]["y"] / native.MM,
                f["rot"],
                1 if f["layer"] == "F.Cu" else 2,
                None,
            ]
            for f in b["footprints"]
        ]
        with zipfile.ZipFile(DEMO) as z:
            self.assertEqual(
                native.match_active(z, ["PCB/demo.epcb"], rows), "PCB/demo.epcb"
            )
            rows[0][1] += 10
            with self.assertRaises(ValueError):
                native.match_active(z, ["PCB/demo.epcb"], rows)

    def test_malformed_records(self):
        for name, value, expected in [
            ("project.json", "{}", "No .epcb"),
            ("bad.epcb", "{", "line 1"),
            ("bad.epcb", "{}", "record array"),
            ("bad.epcb", '["DOCTYPE","PCB"]', "closed board"),
        ]:
            with zipfile.ZipFile(self.path / "bad.epro", "w") as z:
                z.writestr(name, value)
            with self.assertRaisesRegex(ValueError, expected):
                native.read(self.path / "bad.epro")

    def test_cache_integrity(self):
        b = native.prepare(DEMO, self.path)
        self.assertIsNone(live.resolve(b))
        with self.assertRaises(FileExistsError):
            native.prepare(DEMO, self.path)
        (self.path / "native.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            live.resolve(b)
        (self.path / "current.motion.json").write_text(
            json.dumps({"board": live.digest(b)})
        )
        b.write_text("{}")
        with self.assertRaisesRegex(ValueError, "board changed"):
            live.resolve(b)
