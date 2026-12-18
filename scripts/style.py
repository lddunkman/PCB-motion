"""PCB Motion's default end card and timing."""

from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
BPM = 130
ASTRA_SECONDS = 2.15


def end_card(image=None, seconds=None, *, disabled=False):
    if disabled:
        if image is not None or seconds is not None:
            raise ValueError("--no-end-card cannot be combined with a card or duration")
        return None, 0.0
    if seconds is None:
        seconds = ASTRA_SECONDS if image is None else 2.5
    if not 0.6 <= seconds <= 30:
        raise ValueError("Card duration must be in [0.6,30]")
    return (image or ASSETS / "astra.png").resolve(strict=True), seconds
