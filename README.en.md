# PCB Motion

[中文版](README.md) · [Download the demo](docs/orbit.mp4) · [Example shot list](examples/plan.json)

Turn a board layout into a short video. Follow routed nets across pads and vias, reveal the copper stack, watch components land and finish with a sweep across the assembled PCB. Run the scripts directly or install the folder as a Codex Skill.

### Animation previews

| Trace routing | Back-side assembly | Flip and front-side assembly |
| :---: | :---: | :---: |
| ![Trace routing animation](docs/routing.gif) | ![Back-side component assembly](docs/assembly.gif) | ![Board flip and front-side assembly](docs/flip.gif) |

[Download the complete Orbit sample](docs/orbit.mp4). The silent, 33.50-second video uses 20 components and matching STEP groups from a [synthetic test fixture](examples/make_demo.py).

## Install the Skill with an AI assistant

Send the repository link to Codex or another AI assistant that can access GitHub. For example:

> Install the pcb-motion Skill from https://github.com/lddunkman/PCB-motion, preserve any existing version, check the dependencies, and verify the installation with the included example.

After installation, start a new conversation and ask to use `$pcb-motion` with your PCB. Full 3D rendering currently supports Windows x64. First-time setup may need internet access for the runtime and browser. Installing the Skill alone does not automatically install all dependencies.

For the Codex `skill-installer`, ask the assistant to use the repository-root path `.` and the installation name `pcb-motion`.

## Quick start

Run from the repository root in an isolated Python 3.10–3.12 environment. Install FFmpeg with libx264 and ffprobe on PATH. If ffprobe is unavailable, install PyAV with `python -m pip install av`.

```sh
python -m pip install -r requirements.txt
python scripts/doctor.py
python scripts/motion.py examples/demo.epro --mode 2d --auto-plan --out work/routes.jpg
python scripts/motion.py examples/demo.epro --mode 2d --plan examples/plan.json --fps 30 --out work/routes.mp4
```

This produces a contact sheet and a video-only MP4 with the Astra end card. Use fresh output filenames for subsequent runs. Native EasyEDA Pro archive parsing and 2D rendering work without KiCad. The 2D workflow has been tested on Linux and Windows.

## Full 3D demo on Windows x64

Install Node.js 22+ with npm. The installer uses two lockfiles and a temporary directory to create a dedicated renderer in `%LOCALAPPDATA%/pcb-motion/runtime-0.1.0`. Set `PCB_MOTION_RUNTIME` to an absolute path for a different location. Dependency installation and first browser provisioning may need internet access.

```powershell
python tools/install_runtime.py
python scripts/doctor.py --3d
python scripts/native.py examples/demo.epro --step examples/demo.step --work work/orbit
python scripts/motion.py work/orbit/current.pcb.json --inspect-3d --fps 30
python scripts/motion.py work/orbit/current.pcb.json --plan examples/plan.json --explode-layers --fps 30 --out work/orbit.mp4
```

Expect 9 back-side placements followed by 11 front-side placements. Check assembly.json for expected references, missing STEP bodies and skipped placements. The default resolution is 1920×1080 at 60 fps. Native 3D also supports 30 fps.

## Your own board

- **Offline EasyEDA Pro** — Use a compatible .epro archive. For native assembly, add an Outfit STEP export from the same revision with Board and component reference groups. Select a board by name, UUID or full .epcb entry with `--select`. Keep the whole scene folder together.
- **Open EasyEDA Pro document** — Select the intended PCB tab, run `python scripts/live.py --list`, then `python scripts/live.py --session SESSION_ID --work work/capture`. The client needs its official desktop CLI. Add `--layout-only` for 2D. Use work/capture/current.pcb.json for rendering. Use the desktop export path for .epro2 and .eprj2 files.
- **Existing KiCad files** — Supply a .kicad_pcb file directly. The compatibility renderer does not provide automatic dual-face transitions. Curved traces may be omitted.
- **Codex** — Put the complete pcb-motion directory in the project's `.agents/skills/` or your personal `~/.agents/skills/`. Try “Use $pcb-motion to inspect this EasyEDA Pro board and render a 1080p assembly video under 40 seconds.”

```sh
python scripts/motion.py board.epro
python scripts/motion.py board.epro --write-plan work/plan.json
python scripts/motion.py board.epro --step outfit.step --plan work/plan.json --explode-layers --out outputs/film.mp4
```

Each shot requires a real `from` reference and a nonempty `nets` array with matching pads and trace segments. Use a net only once. The sample plan includes a four-beat overhead hold for the copper transition. Auto-generated plans are drafts based on net names. Review circuit meaning before delivery.

## Film rules

- For native assemblies with a populated front, 1–5 back-side parts are omitted from the assembly shots. At 6 or more, the back assembles first, the populated PCB turns 180° and the front assembles last. A back-only board is always shown. Override with `--back-min 1` or explicit `--hero` and `--other-hero` references.
- The 40-second cap includes the flip and the default 2.15-second [GPT-6.3 Astra end card](assets/astra.png), rounded to whole frames. The planner shortens routing first. Native 3D uses graphite lighting by default. Try `--lighting pearl` or `--no-tin`.
- Use `--mode 2d` for routing alone or `--mode 3d` for assembly alone. The demo and default exports have no audio stream. Automatic shots and 3D camera moves retain a 130 BPM timing grid. Use `--end-card card.png` to replace the closing image or `--no-end-card` to end on the PCB.
- Geometry, material shading, clearance and layer spacing are illustrative. Review DNP filtering, absent copper fills and model estimates. Do not rely on the video for manufacturing checks.

Keep private projects, session IDs, work folders and soundtracks out of the repository. Run `python -m unittest discover -s tests -v` for offline regression tests and `python tools/package.py --out dist` for allowlisted release archives.

## Credits

The 3D pipeline adapts source from [Silk Reel by hridaya423](https://github.com/hridaya423/silkreel). PCB Motion integrates native EasyEDA Pro geometry and STEP references, plans assembly by side and renders a continuous board flip. KiCad parsing uses [sexpdata](https://github.com/tkf/sexpdata). See the [third-party notices](THIRD_PARTY_NOTICES.md) for included code and licenses.

Four Skills helped during development. None is bundled or required at runtime.

| Skill | Development use |
| --- | --- |
| [FFmpeg Skill by kajisho5](https://github.com/kajisho5/ffmpeg-skill) | Reference video analysis, editing rhythm and export checks |
| [EasyEDA API Skill by EasyEDA](https://github.com/easyeda/easyeda-api-skill) | PCB object and export API documentation |
| [EasyEDA Agent by zhoushoujianwork](https://github.com/zhoushoujianwork/easyeda-agent) | Reference for desktop integration and project access |
| [Skill Creator by OpenAI](https://github.com/openai/skills/blob/main/skills/.system/skill-creator/SKILL.md) | Skill structure, instructions and validation |

PCB Motion invokes local FFmpeg and the official EasyEDA Pro desktop CLI directly. The closing card is a project design choice. It does not indicate sponsorship, an official product or model verification. See the [OpenAI brand guidelines](https://openai.com/brand/).

Original contributions use [Apache-2.0](LICENSE). See [NOTICE](NOTICE), [third-party notices](THIRD_PARTY_NOTICES.md) and the separate [Remotion license](https://www.remotion.dev/docs/license).
