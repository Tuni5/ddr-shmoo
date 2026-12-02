"""Simulated Arty S7-25. Invented numbers, only for the GUI and the run logic.

The eye is a bit time minus deterministic closure, with Gaussian edges. Closure grows with
the data rate; drive strength and FPGA termination shift it a little. None of this is a
claim about the real board.
"""

from __future__ import annotations

import math
import random
import time

from .. import config

# Builds the simulator can pretend to be: data rate (MT/s) and FPGA input termination (ohm).
SIM_RATES = (600, 667, 800, 900, 1000)
SIM_ODT = (40, 50, 60)


def _q(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2))


class SimTarget:
    name = "SIM"

    def __init__(self, rate_mts: int = 800, odt_fpga: int = 50, seed: int | None = None):
        self.rate = rate_mts
        self.odt = odt_fpga
        self.drive = 34
        self.rng = random.Random(seed)
        self.taps = {0: 0, 1: 0}
        self._trained = {0: {"tap": 20, "bitslip": 3}, 1: {"tap": 20, "bitslip": 3}}
        self._t0 = time.time()
        self._heat = 0.0                      # crude self-heating while a run is busy
        self.step_delay_s = 0.02              # makes a sim run take a few seconds

    # ---- build facts -------------------------------------------------------
    def build(self) -> dict:
        ui = 1e6 / self.rate
        return {
            "ident": f"ddr-shmoo sim · {config.BOARD} · {self.rate} MT/s · ODT {self.odt}",
            "board": config.BOARD,
            "sys_clk_mhz": round(self.rate / 8, 2),
            "rate_mts": self.rate,
            "ui_ps": round(ui, 1),
            "tap_ps": config.TAP_PS,
            "odt_fpga": self.odt,
            "bitstream": f"sim_{self.rate}_odt{self.odt}.bit",
            "sim": True,
        }

    def telemetry(self) -> dict:
        t = time.time() - self._t0
        temp = 41.2 + 0.4 * math.sin(t / 40) + self._heat + self.rng.gauss(0, 0.05)
        return {"temp_c": round(temp, 1),
                "vccint": round(1.000 + self.rng.gauss(0, 0.001), 3),
                "vccaux": round(1.801 + self.rng.gauss(0, 0.001), 3)}

    def trained(self) -> dict:
        return {str(k): dict(v) for k, v in self._trained.items()}

    # ---- knobs ---------------------------------------------------------------
    def set_drive(self, ohms: int) -> None:
        self.drive = ohms

    def set_tap(self, lanes: list[int], tap: int) -> None:
        for lane in lanes:
            self.taps[lane] = tap

    def restore(self) -> None:
        for lane, t in self._trained.items():
            self.taps[lane] = t["tap"]
        self._heat = 0.0

    def fill(self, pattern: str, words: int, seed: int) -> None:
        time.sleep(self.step_delay_s)

    # ---- the eye ---------------------------------------------------------------
    def _ber(self, lane: int, tap: int) -> float:
        ui = 1e6 / self.rate
        center_ps = (20.4 if lane == 0 else 20.1) * config.TAP_PS
        closure = 330 + 0.55 * (self.rate - 800)          # ISI and skew, ps
        closure += {34: 0, 40: 25}[self.drive]
        closure += {40: 18, 50: 0, 60: 45}[self.odt]
        closure += 12 if lane == 1 else 0
        sigma = 22 + 0.02 * (self.rate - 600)
        left = center_ps - ui / 2 + closure / 2
        right = center_ps + ui / 2 - closure / 2
        p = tap * config.TAP_PS
        ber = _q((p - left) / sigma) + _q((right - p) / sigma)
        return min(0.5, ber)

    def check(self, lanes: list[int], pattern: str, words: int, seed: int) -> dict[int, tuple[int, int]]:
        time.sleep(self.step_delay_s)
        self._heat = min(1.5, self._heat + 0.01)
        return {lane: self._check1(lane, words) for lane in lanes}

    def _check1(self, lane: int, words: int) -> tuple[int, int]:
        bits = words * 16                    # 32-bit word, 16 bits of it are this lane
        ber = self._ber(lane, self.taps[lane])
        mean = ber * bits
        if mean > 50:
            errors = max(0, int(self.rng.gauss(mean, math.sqrt(mean))))
        else:                                # Poisson by inversion for the rare-error tails
            L, k, p = math.exp(-mean), 0, 1.0
            while True:
                p *= self.rng.random()
                if p <= L:
                    break
                k += 1
            errors = k
        return min(errors, bits), bits

    def close(self) -> None:
        pass
