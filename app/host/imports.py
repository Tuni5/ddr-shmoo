"""Eye scans from tools/eyescan.py (runs/eye_<rate>_*.csv) as read-only runs, plus facts per build.

A CSV becomes the same view as a JSONL run, so Eye, Shmoo and Compare draw it like any other run.
Rate comes from the file name; sys clock and Vivado timing from builds/build_<rate>/.
"""

from __future__ import annotations

import csv
import json
import re
import time
from functools import lru_cache
from pathlib import Path

from . import config
from .eye import window

NAME_RE = re.compile(r"^eye_(\d{3,4})_.*\.csv$")


def _num(s):
    try:
        return float(s)
    except ValueError:
        return None


@lru_cache(maxsize=64)
def _timing(rpt: str, mtime: float) -> dict:
    """WNS/WHS/WPWS from the Vivado timing summary (digilent_arty_s7_timing.rpt)."""
    txt = Path(rpt).read_text(errors="replace")
    i = txt.find("Design Timing Summary")
    if i < 0:
        return {}
    for line in txt[i:].splitlines()[1:40]:
        f = line.split()
        if len(f) >= 9 and re.fullmatch(r"-?\d+\.\d+", f[0]):
            return {"wns_ns": _num(f[0]), "whs_ns": _num(f[4]), "wpws_ns": _num(f[8])}
    return {}


def build_facts(rate: int) -> dict:
    d = config.BUILDS_DIR / f"build_{rate}"
    out = {"build_dir": d.name if d.exists() else None}
    csr = d / "csr.csv"
    if csr.exists():
        for row in csv.reader(csr.open()):
            if len(row) > 2 and row[0] == "constant" and row[1] == "config_clock_frequency":
                out["sys_clk_mhz"] = round(int(row[2]) / 1e6, 3)
            if len(row) > 2 and row[0] == "constant" and row[1] == "config_identifier":
                out["ident"] = row[2]
    rpt = d / "gateware" / "digilent_arty_s7_timing.rpt"
    if rpt.exists():
        out.update(_timing(str(rpt), rpt.stat().st_mtime))
    return out


def notes() -> dict:
    try:
        return json.loads(config.RATE_NOTES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def csv_files(directory: Path | None = None) -> list[Path]:
    d = directory or config.RUNS_DIR
    return [p for p in d.glob("eye_*.csv") if NAME_RE.match(p.name)]


def load_csv(path: Path) -> dict:
    rate = int(NAME_RE.match(path.name).group(1))
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    taps = len(rows)
    e = {0: [None] * taps, 1: [None] * taps}
    bits = {0: [0] * taps, 1: [0] * taps}
    for r in rows:
        t = int(r["tap"])
        b = int(r["bits_per_lane"])
        for lane in (0, 1):
            e[lane][t] = int(r[f"errors_lane{lane}"])
            bits[lane][t] = b
    ui = round(1e6 / rate, 1)
    bf = build_facts(rate)
    build = {"ident": bf.get("ident", "eyescan"), "board": config.BOARD,
             "sys_clk_mhz": bf.get("sys_clk_mhz", round(rate / 8, 3)), "rate_mts": rate, "ui_ps": ui,
             "tap_ps": config.TAP_PS, "odt_fpga": config.ODT_FPGA, "bitstream": None, "sim": False,
             "ident_ok": True, **{k: bf[k] for k in ("wns_ns", "whs_ns", "wpws_ns", "build_dir") if k in bf}}
    lanes = {}
    for lane in (0, 1):
        w = window(e[lane], config.TAP_PS, ui, None)
        lanes[str(lane)] = {"errors": e[lane], "bits": bits[lane], "window": w.as_dict()}
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))
    return {"id": "csv:" + path.stem, "stamp": stamp, "build": build,
            "settings": {"lanes": [0, 1], "taps": taps, "words": max(bits[0]) // 16, "pattern": "eyescan",
                         "repeats": 1, "drive": 34, "seed": None},
            "board": {}, "state": "done", "message": "", "lanes": lanes, "temp_range": None,
            "steps": taps * 2, "steps_total": taps * 2, "source": "eyescan", "file": path.name}
