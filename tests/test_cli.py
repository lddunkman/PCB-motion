"""Public CLI checks, including one real 1080p encode."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from motion import probe


class Entrypoint(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pcb motion ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.src = self.work / "示例 board.epro"
        shutil.copyfile(ROOT / "examples/demo.epro", self.src)
        self.content = self.src.read_bytes()

    def cli(self, *args, fail=None):
        p = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                str(ROOT / "scripts/motion.py"),
                self.src,
                *args,
            ],
            cwd=self.work,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=100,
        )
        self.assertEqual(self.content, self.src.read_bytes())
        if fail:
            self.assertNotEqual(p.returncode, 0, p.stdout)
            self.assertIn(fail, p.stdout)
        else:
            self.assertEqual(p.returncode, 0, p.stdout)
        return p.stdout

    def test_kicad_compatibility(self):
        self.src = self.work / "sample.kicad_pcb"
        self.src.write_text("""(kicad_pcb
          (net 1 "DATA")
          (gr_rect (start 0 0) (end 20 10) (layer "Edge.Cuts"))
          (footprint "Test" (layer "F.Cu") (at 4 5)
            (property "Reference" "J1")
            (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "DATA")))
          (segment (start 4 5) (end 16 5) (width 0.3) (layer "F.Cu") (net 1)))""")
        self.content = self.src.read_bytes()
        self.cli("--write-plan", "kicad.json")
        draft = json.loads((self.work / "kicad.json").read_text())
        self.assertEqual(draft["shots"][0]["nets"], ["DATA"])
        self.cli("--mode", "2d", "--plan", "kicad.json", "--out", "sheet.jpg")
        self.assertTrue((self.work / "sheet.jpg").is_file())

    def test_auto_and_sheet(self):
        self.cli("--write-plan", "shots.json")
        data = json.loads((self.work / "shots.json").read_text())
        self.assertEqual(data["shots"][0]["from"], "J1")
        self.cli("--auto-plan", "--mode", "2d", "--out", "sheet.jpg")
        self.assertGreater((self.work / "sheet.jpg").stat().st_size, 5000)
        self.cli("--write-plan", "shots.json", fail="unused")
        self.cli("--plan", "shots.json", "--out", "sheet.jpg", fail="new --out")

    def test_no_step_and_no_misleading_inspection(self):
        self.cli("--inspect-3d", fail="matching Outfit")
        self.cli("--auto-plan", "--out", "out.mp4", fail="matching Outfit")
        self.cli("--auto-plan", "--plan", "plan.json", fail="not allowed")
        self.cli(
            "--mode",
            "2d",
            "--auto-plan",
            "--out",
            "out.mp4",
            "--audio-start",
            "nan",
            fail="offset",
        )

    def test_no_pad_or_missing_track(self):
        for name, origin, message in [
            ("VCC", "ZZ", "No pad"),
            ("UNKNOWN", "J1", "No pad"),
        ]:
            data = {"shots": [{"from": origin, "nets": [name]}]}
            (self.work / "plan.json").write_text(json.dumps(data))
            self.cli(
                "--mode",
                "2d",
                "--out",
                "sheet.jpg",
                "--plan",
                "plan.json",
                fail=message,
            )

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_silent_astra_is_default(self):
        from PIL import Image, ImageChops, ImageStat
        import io

        data = {"duration": 2, "shots": [{"from": "J1", "nets": ["VCC"]}]}
        (self.work / "plan.json").write_text(json.dumps(data))
        args = ("--mode", "2d", "--plan", "plan.json", "--fps", "30")
        self.cli(*args, "--out", "silent.mp4")
        video, audio = probe(self.work / "silent.mp4")
        self.assertIsNone(audio)
        self.assertEqual(int(video["nb_frames"]), 60 + round(2.15 * 30))
        frame = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                "3",
                "-i",
                str(self.work / "silent.mp4"),
                "-frames:v",
                "1",
                "-c:v",
                "png",
                "-f",
                "image2pipe",
                "-",
            ]
        )
        with (
            Image.open(io.BytesIO(frame)) as image,
            Image.open(ROOT / "assets/astra.png") as original,
        ):
            a = image.convert("L")
            b = original.convert("L")
            self.assertGreater(ImageStat.Stat(a).mean[0], 1)
            self.assertLess(ImageStat.Stat(ImageChops.difference(a, b)).mean[0], 1.5)
        self.cli(*args, "--out", "without.mp4", "--no-end-card")
        video, audio = probe(self.work / "without.mp4")
        self.assertEqual(int(video["nb_frames"]), 60)
        self.assertIsNone(audio)

    def test_card_options(self):
        self.cli("--astra", "--no-end-card", fail="not allowed")
        self.cli("--no-end-card", "--card-seconds", "1", fail="cannot be combined")
        self.cli("--astra", "--card-seconds", "nan", fail="Card duration")
        self.cli("--audio", "track.wav", "--mute", fail="not allowed")

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_card_audio_and_mp4(self):
        from PIL import Image

        card = self.work / "card.png"
        Image.new("RGB", (480, 320), "navy").save(card)
        track = self.work / "bed.wav"
        with wave.open(str(track), "w") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            stream.writeframes(bytes(32000))
        self.cli("--audio", track, "--audio-start", "2", fail="beyond")
        data = {"duration": 2, "shots": [{"from": "J1", "nets": ["SDA"]}]}
        (self.work / "plan.json").write_text(json.dumps(data))
        self.cli(
            "--mode",
            "2d",
            "--plan",
            "plan.json",
            "--out",
            "demo.mp4",
            "--fps",
            "30",
            "--end-card",
            card,
            "--card-seconds",
            "1",
            "--audio",
            track,
            "--audio-start",
            ".1",
        )
        video, audio = probe(self.work / "demo.mp4")
        self.assertEqual(
            (video["width"], video["height"], video["r_frame_rate"]),
            (1920, 1080, "30/1"),
        )
        self.assertAlmostEqual(float(video["duration"]), 3, delta=0.04)
        self.assertAlmostEqual(float(audio["duration"]), 3, delta=0.08)
