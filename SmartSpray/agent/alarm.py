"""Sounds the warning alarm on the PC."""

from __future__ import annotations

import sys

BEEPS = 3


def sound_alarm(message: str) -> None:
    """Print the warning and beep. Blocks until the beeps finish."""
    print(f"\n*** ALARM: {message} ***", flush=True)
    if sys.platform == "win32":
        import winsound

        for _ in range(BEEPS):
            winsound.Beep(1000, 500)  # 1000 Hz for half a second
    else:
        print("\a" * BEEPS, end="", flush=True)  # terminal bell
