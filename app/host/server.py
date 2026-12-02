"""ddr-shmoo host: serves the GUI and runs the sweeps. The host computes, the GUI only draws.

    python -m host.server            # then open http://127.0.0.1:8770
"""

from __future__ import annotations

import collections
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import config, runs
from .imports import NAME_RE, load_csv, build_facts, notes
from .sweep import Sweep
from .target import open_target, SIM_RATES, SIM_ODT, SimTarget

app = FastAPI(title="ddr-shmoo")
RUNS_DIR: Path = config.RUNS_DIR


class Bench:
    def __init__(self):
        self.target = None
        self.port = None
        self.lock = threading.Lock()
        self.sweep: Sweep | None = None
        self.log = collections.deque(maxlen=400)
        self.telemetry = {}
        self.build = None

    def say(self, msg: str) -> None:
        self.log.append({"t": time.strftime("%H:%M:%S"), "msg": msg})

    def busy(self) -> bool:
        return self.sweep is not None and self.sweep.is_alive()


bench = Bench()


def _poll():
    while True:
        time.sleep(config.TELEMETRY_PERIOD_S)
        if bench.target is not None and not bench.busy():
            try:
                with bench.lock:
                    bench.telemetry = bench.target.telemetry()
            except Exception as e:
                bench.telemetry = {}
                bench.say(f"telemetry: {e}")
        elif bench.busy() and bench.sweep.steps:
            bench.telemetry = {**bench.telemetry, "temp_c": bench.sweep.steps[-1].get("temp_c")}


threading.Thread(target=_poll, daemon=True).start()


# ---- link ----------------------------------------------------------------------
class Connect(BaseModel):
    port: str = "SIM"


@app.post("/api/link/connect")
def connect(c: Connect):
    if bench.busy():
        raise HTTPException(409, "run active")
    if bench.target is not None:
        bench.target.close()
    try:
        bench.target = open_target(c.port)
    except Exception as e:
        bench.target = None
        bench.say(f"connect {c.port} failed: {e}")
        raise HTTPException(400, str(e))
    bench.port = c.port
    bench.build = bench.target.build()
    bench.telemetry = bench.target.telemetry()
    bench.say(f"connected {c.port} · {bench.build['ident']}")
    if bench.build.get("ident_ok") is False:
        bench.say("ident differs from csr.csv: wrong bitstream or wrong build folder")
    if bench.build.get("boot_log"):
        bench.say(f"boot log {bench.build['boot_log']}")
    elif not bench.build.get("sim"):
        bench.say("no boot.log: trained taps unknown, run will not restore them")
    tr = bench.target.trained()
    bench.say("trained " + (", ".join(f"L{k} tap {v['tap']} bitslip {v['bitslip']}" for k, v in tr.items()) or "(unknown)"))
    return status()


@app.post("/api/link/disconnect")
def disconnect():
    if bench.busy():
        raise HTTPException(409, "run active")
    if bench.target is not None:
        bench.target.close()
        bench.say(f"disconnected {bench.port}")
    bench.target, bench.port, bench.build = None, None, None
    return status()


class SimBuild(BaseModel):
    rate_mts: int
    odt_fpga: int


@app.post("/api/sim/build")
def sim_build(b: SimBuild):
    """Stands in for loading another bitstream. Only for the simulator."""
    if not isinstance(bench.target, SimTarget):
        raise HTTPException(400, "not the simulator")
    if bench.busy():
        raise HTTPException(409, "run active")
    if b.rate_mts not in SIM_RATES or b.odt_fpga not in SIM_ODT:
        raise HTTPException(400, "no such sim build")
    bench.target.rate, bench.target.odt = b.rate_mts, b.odt_fpga
    bench.build = bench.target.build()
    bench.say(f"loaded {bench.build['bitstream']}")
    return status()


# ---- runs --------------------------------------------------------------------
class RunSettings(BaseModel):
    lanes: list[int] = Field(default_factory=lambda: list(config.LANES))
    taps: int = config.TAPS
    words: int = config.DEFAULT_WORDS
    pattern: str = "prbs"
    repeats: int = 1
    drive: int = 34
    seed: int = 1


@app.post("/api/run/start")
def run_start(s: RunSettings):
    if bench.target is None:
        raise HTTPException(400, "not connected")
    if bench.busy():
        raise HTTPException(409, "run active")
    if not s.lanes or any(l not in config.LANES for l in s.lanes):
        raise HTTPException(400, "lanes")
    if not (1 <= s.taps <= config.TAPS):
        raise HTTPException(400, "taps")
    if not (256 <= s.words <= config.MAX_WORDS):
        raise HTTPException(400, "words")
    if s.pattern not in config.PATTERNS or s.drive not in config.DRIVE_OHMS or not (1 <= s.repeats <= 100):
        raise HTTPException(400, "settings")
    bench.sweep = Sweep(bench.target, bench.lock, s.model_dump(), bench.say, RUNS_DIR)
    bench.sweep.start()
    return status()


@app.post("/api/run/stop")
def run_stop():
    if bench.busy():
        bench.sweep.stop_flag.set()
    return status()


@app.get("/api/runs")
def runs_list():
    return runs.list_runs(RUNS_DIR)


@app.get("/api/runs/{run_id}")
def run_get(run_id: str):
    if bench.sweep and bench.sweep.run_id == run_id and bench.sweep.header:
        return bench.sweep.view()
    if run_id.startswith("csv:"):
        name = run_id[4:] + ".csv"
        p = RUNS_DIR / name
        if "/" in name or "\\" in name or not p.exists() or not NAME_RE.match(name):
            raise HTTPException(404, "no such scan")
        return load_csv(p)
    p = RUNS_DIR / f"{run_id}.jsonl"
    if not p.exists() or "/" in run_id:
        raise HTTPException(404, "no such run")
    return runs.load(p)


@app.get("/api/status")
def status():
    sw = bench.sweep
    run = {"state": "idle"}
    if sw is not None:
        run = {"state": sw.state if not sw.is_alive() else "running", "id": sw.run_id,
               "message": sw.message, "current": sw.current,
               "done": len(sw.steps), "total": len(sw.s["lanes"]) * sw.s["taps"]}
    return {
        "link": {"port": bench.port, "connected": bench.target is not None,
                 "sim": isinstance(bench.target, SimTarget)},
        "build": bench.build,
        "trained": bench.target.trained() if bench.target is not None else {},
        "board": bench.telemetry,
        "run": run,
        "log": list(bench.log)[-120:],
        "sim_builds": {"rates": SIM_RATES, "odt": SIM_ODT},
    }


@app.get("/api/rates")
def rates():
    """Facts per data rate for the Shmoo tab: build, Vivado timing, notes."""
    out = {}
    if config.BUILDS_DIR.exists():
        for d in config.BUILDS_DIR.glob("build_*"):
            try:
                r = int(d.name.split("_")[1])
            except ValueError:
                continue
            out[str(r)] = build_facts(r)
    for r, n in notes().items():
        out.setdefault(str(r), {})["note"] = n
    return {"spec_mts": config.SPEC_MTS, "rates": out}


@app.get("/")
def index():
    return FileResponse(config.UI_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8770, log_level="warning")
