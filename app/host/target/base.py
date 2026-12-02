"""What the run needs from a board. Two implementations: sim.py and litex.py."""

from __future__ import annotations

from typing import Protocol


class Target(Protocol):
    name: str

    def build(self) -> dict:
        """Facts fixed by the bitstream.

        keys: ident, board, sys_clk_mhz, rate_mts, ui_ps, tap_ps, odt_fpga, bitstream, sim
        """

    def telemetry(self) -> dict:
        """XADC: temp_c, vccint, vccaux. Values are None without XADC."""

    def trained(self) -> dict:
        """Result of the BIOS read leveling: {"0": {"tap": 20, "bitslip": 3}, ...}. Empty if unknown."""

    def set_drive(self, ohms: int) -> None:
        """Memory output drive strength via MR1 (34 or 40 ohm)."""

    def set_tap(self, lanes: list[int], tap: int) -> None:
        """Read delay of the given byte lanes, absolute tap. Lanes not listed keep their tap."""

    def fill(self, pattern: str, words: int, seed: int) -> None:
        """Write the test pattern once, at the trained taps. Writes do not depend on the read delay."""

    def check(self, lanes: list[int], pattern: str, words: int, seed: int) -> dict[int, tuple[int, int]]:
        """Read back once and compare. Returns {lane: (bit errors, bits compared)}."""

    def restore(self) -> None:
        """Put the trained taps back, so the memory works after the run."""

    def close(self) -> None: ...


# Bits of each 32-bit bus word that belong to a byte lane of a x16 DDR3:
# every 16-bit beat carries lane 0 in its low byte and lane 1 in its high byte.
# Checked on the board by tools/probe.py --lanes.
LANE_MASK = {0: 0x00FF00FF, 1: 0xFF00FF00}


def pattern_words(pattern: str, words: int, seed: int) -> list[int]:
    if pattern == "aa55":
        return [0xAA55AA55 if i % 2 else 0x55AA55AA for i in range(words)]
    if pattern == "walk":
        return [(1 << (i % 32)) for i in range(words)]
    # prbs: 32-bit xorshift, cheap and deterministic from the seed
    x = (seed * 2654435761 + 1) & 0xFFFFFFFF or 1
    out = []
    for _ in range(words):
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        out.append(x)
    return out


def count_errors(got: list[int], want: list[int], lanes: list[int]) -> dict[int, tuple[int, int]]:
    out = {}
    for lane in lanes:
        m = LANE_MASK[lane]
        e = 0
        for a, b in zip(got, want):
            d = (a ^ b) & m
            if d:
                e += bin(d).count("1")
        out[lane] = (e, len(want) * 16)
    return out
