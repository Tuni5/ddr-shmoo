"""Read-eye analysis: from error counts per tap to a window with edges, width and center.

Pure functions, no I/O. The GUI only draws what comes out of here.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class Window:
    first: int | None        # first passing tap of the widest window
    last: int | None         # last passing tap
    taps: int                # passing taps in the window
    width_ps: float          # taps * tap_ps (±1 tap at each edge)
    ui_pct: float            # width as share of one bit time
    center: float | None     # tap in the middle of the window
    trained: int | None      # tap the controller chose at training
    offset: float | None     # trained - center, in taps

    def as_dict(self) -> dict:
        return asdict(self)


def window(errors: list[int | None], tap_ps: float, ui_ps: float, trained: int | None = None) -> Window:
    """Widest run of taps with zero errors. None means not measured and breaks a run."""
    best = (None, None)
    start = None
    for i, e in enumerate(list(errors) + [1]):          # sentinel closes an open run
        if e == 0:
            start = i if start is None else start
        elif start is not None:
            if best[0] is None or (i - start) > (best[1] - best[0] + 1):
                best = (start, i - 1)
            start = None
    first, last = best
    if first is None:
        return Window(None, None, 0, 0.0, 0.0, None, trained, None)
    taps = last - first + 1
    width = taps * tap_ps
    center = (first + last) / 2
    return Window(first, last, taps, width, 100.0 * width / ui_ps, center, trained,
                  None if trained is None else trained - center)


def ber(errors: int, bits: int) -> float | None:
    return None if bits <= 0 else errors / bits
