"""Offline publication checks. Do not copy any local project into an archive."""

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from urllib.parse import urlparse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import package


class Distribution(unittest.TestCase):
    def test_locked_runtime(self):
        for folder in (ROOT / "runtime", ROOT / "runtime/director-build"):
            pkg = json.loads((folder / "package.json").read_text())
            deps = json.loads((folder / "package-lock.json").read_text())["packages"]
            self.assertTrue(pkg["private"])
            self.assertEqual(pkg["dependencies"], deps[""]["dependencies"])
            for name, version in pkg["dependencies"].items():
                self.assertEqual(deps["node_modules/" + name]["version"], version)
            for name, info in deps.items():
                if not name:
                    continue
                url = urlparse(info["resolved"])
                self.assertEqual(
                    (url.scheme, url.netloc), ("https", "registry.npmjs.org")
                )
                self.assertTrue(info["integrity"].startswith("sha512-"))

    def test_skill_and_doc_links(self):
        files = package.allowed()
        for name in files:
            if not name.endswith(".md"):
                continue
            for link in re.findall(
                r"\]\(([^ )]+)\)", (ROOT / name).read_text(encoding="utf-8")
            ):
                if link.startswith(("https://", "#")):
                    continue
                path = (ROOT / name).parent / link.split("#")[0]
                rel = path.resolve().relative_to(ROOT).as_posix()
                if path.is_dir():
                    self.assertTrue(any(f.startswith(rel + "/") for f in files), rel)
                else:
                    self.assertIn(rel, files)
        self.assertIn(
            "name: pcb-motion", (ROOT / "SKILL.md").read_text(encoding="utf-8")
        )
        self.assertIn(
            "$pcb-motion", (ROOT / "agents/openai.yaml").read_text(encoding="utf-8")
        )

    def test_demo_has_video_only(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from motion import probe

        video, audio = probe(ROOT / "docs/orbit.mp4")
        self.assertIsNone(audio)
        self.assertEqual((video["width"], video["height"]), (1280, 720))
        self.assertLessEqual(float(video["duration"]), 40)
        self.assertFalse(
            any(
                Path(f).suffix.lower()
                in {".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg"}
                for f in package.allowed()
            )
        )

    def test_packaging(self):
        with tempfile.TemporaryDirectory() as tmp:
            package.build(Path(tmp))
            for kind in ("github", "skill"):
                with zipfile.ZipFile(Path(tmp) / f"pcb-motion-{kind}.zip") as z:
                    names = set(z.namelist())
                    for required in (
                        "SKILL.md",
                        "assets/astra.png",
                        "NOTICE",
                        "LICENSE",
                        "scripts/sexpdata.LICENSE",
                        "scripts/director/silkreel/LICENSE",
                        "tools/install_runtime.py",
                        "runtime/package-lock.json",
                        "examples/demo.step",
                    ):
                        self.assertIn("pcb-motion/" + required, names)
                    self.assertEqual(
                        "pcb-motion/docs/orbit.mp4" in names, kind == "github"
                    )
                    self.assertFalse(
                        any(
                            "/work/" in p or "/.git/" in p or "node_modules/" in p
                            for p in names
                        )
                    )
                    self.assertEqual(
                        [p for p in names if p.endswith(".epro")],
                        ["pcb-motion/examples/demo.epro"],
                    )
