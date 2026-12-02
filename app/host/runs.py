"""Run records: one JSONL file per run. Header, one line per step, end line.

A finished run looks the same when loaded again; the GUI never sees anything else.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import config
from .eye import window


class RunFile:
    def __init__(self, run_id: str, directory: Path | None = None):
        self.dir = directory or config.RUNS_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / f"{run_id}.jsonl"
        self._f = self.path.open("a", encoding="utf-8")

    def write(self, rec: dict) -> None:
        self._f.write(json.dumps(rec, separators=(",", ":")) + "\n")
        self._f.flush()

    def close(self) -> None:
        self._f.close()


def new_run_id(directory: Path | None = None) -> str:
    d = directory or config.RUNS_DIR
    base = time.strftime("%Y%m%d-%H%M%S")
    rid, n = base, 1
    while (d / f"{rid}.jsonl").exists():
        n += 1
        rid = f"{base}-{n}"
    return rid


def load(path: Path) -> dict:
    """Turn a run file into the view the GUI draws."""
    header, steps, end = None, [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        kind = rec.get("type")
        if kind == "header":
            header = rec
        elif kind == "step":
            steps.append(rec)
        elif kind == "end":
            end = rec
    if header is None:
        raise ValueError(f"{path.name}: no header")
    return view(header, steps, end)


def view(header: dict, steps: list[dict], end: dict | None) -> dict:
    build, s = header["build"], header["settings"]
    taps = s["taps"]
    trained = (end or {}).get("trained") or header.get("trained") or {}
    lanes = {}
    for lane in s["lanes"]:
        errs: list[int | None] = [None] * taps
        bits: list[int] = [0] * taps
        for st in steps:
            if st["lane"] == lane and 0 <= st["tap"] < taps:
                errs[st["tap"]] = st["errors"]
                bits[st["tap"]] = st["bits"]
        t = trained.get(str(lane), {}).get("tap")
        w = window(errs, build["tap_ps"], build["ui_ps"], t)
        lanes[str(lane)] = {"errors": errs, "bits": bits, "window": w.as_dict()}
    temps = [st["temp_c"] for st in steps if st.get("temp_c") is not None]
    return {
        "id": header["run_id"],
        "stamp": header["stamp"],
        "build": build,
        "settings": s,
        "board": header.get("board", {}),
        "state": (end or {}).get("state", "running"),
        "message": (end or {}).get("message", ""),
        "lanes": lanes,
        "temp_range": [min(temps), max(temps)] if temps else None,
        "steps": len(steps),
        "steps_total": len(s["lanes"]) * taps,
    }


def list_runs(directory: Path | None = None) -> list[dict]:
    """App runs (JSONL) and eye scans (CSV), newest first."""
    from .imports import csv_files, load_csv
    d = directory or config.RUNS_DIR
    views = []
    for p in d.glob("*.jsonl"):
        try:
            views.append((p.stat().st_mtime, load(p)))
        except Exception:
            continue
    for p in csv_files(d):
        try:
            views.append((p.stat().st_mtime, load_csv(p)))
        except Exception:
            continue
    views.sort(key=lambda x: x[0], reverse=True)
    out = []
    for _, v in views:
        out.append({"id": v["id"], "stamp": v["stamp"], "state": v["state"],
                    "rate_mts": v["build"]["rate_mts"], "odt": v["build"]["odt_fpga"],
                    "drive": v["settings"]["drive"], "source": v.get("source", "app"),
                    "ident_ok": v["build"].get("ident_ok", True),
                    "label": label(v)})
    return out


def label(v: dict) -> str:
    b, s = v["build"], v["settings"]
    return f'{v["stamp"]} · {b["rate_mts"]} MT/s · {s["drive"]}/{b["odt_fpga"]} Ω'
