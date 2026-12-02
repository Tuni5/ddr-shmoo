"""The real board (Arty S7-25) through litex_server and UARTbone.

Matches the build of 26.11.2026 (builds\\build_800\\csr.csv): ddrphy at 0xf0000800, sdram at 0xf0002000,
main_ram at 0x40000000, no L2 (--l2-size 0), no XADC yet.

Before a run:
    1. Bitstream loaded, BIOS at its prompt (no memtest running).
    2. litex_server --uart --uart-port COM11 --uart-baudrate 460800
    3. Close xterm.py: it polls the crossover UART and halves the bandwidth.

What the host does to the board:
    - ddrphy_dly_sel / rdly_dq_rst / rdly_dq_inc: read delay per lane (both lanes at once).
    - Reads and writes in main_ram at TEST_OFFSET (16 MiB in, BIOS does not use main_ram).
    - Bitslip is never touched. The trained taps come from the BIOS boot log and are put
      back after every run and on close.
    - MR1 is only written when a run asks for 40 ohm (precharge all, MRS, back to hardware).
"""

from __future__ import annotations

import re
import time
from pathlib import Path

from .. import config
from .base import count_errors, pattern_words

TEST_OFFSET = 16 << 20

# litedram: DFII_CONTROL_SOFTWARE / _HARDWARE (liblitedram/sdram.c)
DFII_SEL, DFII_CKE, DFII_ODT, DFII_RESET_N = 0x01, 0x02, 0x04, 0x08
DFII_SOFTWARE = DFII_CKE | DFII_ODT | DFII_RESET_N
DFII_HARDWARE = DFII_SEL
CMD_CS, CMD_WE, CMD_CAS, CMD_RAS = 0x01, 0x02, 0x04, 0x08

# MR1 as the build's init writes it (sdram_phy.h): 0x006 = drive 34 ohm (A1) + RTT_NOM 60 ohm (A2).
MR1 = {34: 0x006, 40: 0x004}
MR1_BUILD_DRIVE = 34

# BIOS lines (liblitedram/sdram.c):
#   "  m0, b03: |00000000000000111111111111110000| delays: 20+-06"
#   "  best: m0, b03 delays: 20+-06"
SCAN_RE = re.compile(r"m(\d+),\s*b(\d+):\s*\|([01]+)\|\s*delays:\s*(\d+)\s*\+-\s*(\d+)")
BEST_RE = re.compile(r"best:\s*m(\d+),\s*b(\d+)[^\n]*?delays:\s*(\d+)\s*\+-\s*(\d+)")


def trained_from_log(text: str) -> dict:
    """Trained tap and bitslip per module (= byte lane). The last boot in the log counts."""
    i = text.rfind("Read leveling")
    if i > 0:
        text = text[i:]
    out: dict[str, dict] = {}
    for m in BEST_RE.finditer(text):
        out[m.group(1)] = {"tap": int(m.group(3)), "bitslip": int(m.group(2)), "half": int(m.group(4))}
    if out:
        return out
    for m in SCAN_RE.finditer(text):                      # no "best:" line: widest window wins
        lane, width = m.group(1), m.group(3).count("1")
        if lane not in out or width > out[lane]["width"]:
            out[lane] = {"tap": int(m.group(4)), "bitslip": int(m.group(2)),
                         "half": int(m.group(5)), "width": width}
    return out


class LitexTarget:
    name = "LITEX"

    def __init__(self, host: str = "localhost", port: int = 1234, csr_csv: str | Path | None = None):
        from litex import RemoteClient          # imported here so the sim runs without LiteX
        csr = Path(csr_csv or config.CSR_CSV)
        if not csr.exists():
            raise FileNotFoundError(f"{csr} (csr.csv of the loaded build)")
        self.wb = RemoteClient(host=host, port=port, csr_csv=str(csr))
        self.wb.open()
        self.regs = self.wb.regs
        self.base = self.wb.mems.main_ram.base
        self.drive = MR1_BUILD_DRIVE
        self.log_source = None
        self._trained = {}
        for p in config.BOOT_LOGS:
            if Path(p).exists():
                self._trained = trained_from_log(Path(p).read_text(errors="replace"))
                self.log_source = str(p)
                break
        self._ident = self._read_ident()
        expected = getattr(self.wb.constants, "config_identifier", None)
        self.ident_ok = expected is None or self._ident == expected

    # ---- build facts ----------------------------------------------------------
    def _read_ident(self) -> str:
        try:
            chars = self.wb.read(self.wb.bases.identifier_mem, 128)
            s = ""
            for c in chars:
                c &= 0xFF
                if c == 0:
                    break
                s += chr(c)
            return s
        except Exception as e:
            return f"(identifier not readable: {e})"

    def build(self) -> dict:
        sys_clk = self.wb.constants.config_clock_frequency / 1e6
        rate = int(round(sys_clk * 8))            # 1:4 PHY, DDR: 8 transfers per sys clock
        return {"ident": self._ident, "board": config.BOARD, "sys_clk_mhz": round(sys_clk, 2),
                "rate_mts": rate, "ui_ps": round(1e6 / rate, 1), "tap_ps": config.TAP_PS,
                "odt_fpga": config.ODT_FPGA, "bitstream": None, "sim": False,
                "ident_ok": self.ident_ok, "boot_log": self.log_source}

    def telemetry(self) -> dict:
        def adc(name, f):
            r = getattr(self.regs, name, None)
            return None if r is None else round(f(r.read()), 3)
        return {"temp_c": adc("xadc_temperature", lambda v: v * 503.975 / 4096 - 273.15),
                "vccint": adc("xadc_vccint", lambda v: v * 3 / 4096),
                "vccaux": adc("xadc_vccaux", lambda v: v * 3 / 4096)}

    def trained(self) -> dict:
        return {k: {"tap": v["tap"], "bitslip": v["bitslip"]} for k, v in self._trained.items()}

    # ---- knobs ------------------------------------------------------------------
    def set_tap(self, lanes: list[int], tap: int) -> None:
        mask = 0
        for lane in lanes:
            mask |= 1 << lane
        r = self.regs
        r.ddrphy_dly_sel.write(mask)
        r.ddrphy_rdly_dq_rst.write(1)
        for _ in range(tap):
            r.ddrphy_rdly_dq_inc.write(1)
        r.ddrphy_dly_sel.write(0)

    def set_drive(self, ohms: int) -> None:
        if ohms == self.drive:
            return
        r = self.regs
        r.sdram_dfii_control.write(DFII_SOFTWARE)
        try:
            # precharge all (A10 = 1), then MRS to MR1
            r.sdram_dfii_pi0_address.write(0x400)
            r.sdram_dfii_pi0_baddress.write(0)
            r.sdram_dfii_pi0_command.write(CMD_RAS | CMD_WE | CMD_CS)
            r.sdram_dfii_pi0_command_issue.write(1)
            r.sdram_dfii_pi0_address.write(MR1[ohms])
            r.sdram_dfii_pi0_baddress.write(1)
            r.sdram_dfii_pi0_command.write(CMD_RAS | CMD_CAS | CMD_WE | CMD_CS)
            r.sdram_dfii_pi0_command_issue.write(1)
        finally:
            r.sdram_dfii_control.write(DFII_HARDWARE)
        self.drive = ohms

    def restore(self) -> None:
        for lane, t in self._trained.items():
            self.set_tap([int(lane)], t["tap"])

    # ---- memory test ------------------------------------------------------------
    def _pattern(self, pattern: str, words: int, seed: int) -> list[int]:
        key = (pattern, words, seed)
        if getattr(self, "_want_key", None) != key:
            self._want, self._want_key = pattern_words(pattern, words, seed), key
        return self._want

    def fill(self, pattern: str, words: int, seed: int) -> None:
        self.wb.write(self.base + TEST_OFFSET, self._pattern(pattern, words, seed))

    def check(self, lanes: list[int], pattern: str, words: int, seed: int) -> dict[int, tuple[int, int]]:
        got = self.wb.read(self.base + TEST_OFFSET, words)
        return count_errors(got, self._pattern(pattern, words, seed), lanes)

    def close(self) -> None:
        try:
            if self.drive != MR1_BUILD_DRIVE:
                self.set_drive(MR1_BUILD_DRIVE)
            self.restore()
        finally:
            self.wb.close()
