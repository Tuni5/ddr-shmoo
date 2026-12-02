"""One run: step the read delay of all selected lanes through every tap and count bit errors.

The pattern is written once at the trained delay; only reads are repeated per tap.
Each read is compared per lane through the lane masks, so both lanes are measured in one pass.
Afterwards the trained taps are put back.
"""

from __future__ import annotations

import threading
import time

from . import runs


class Sweep(threading.Thread):
    def __init__(self, target, lock: threading.Lock, settings: dict, log, run_dir=None):
        super().__init__(daemon=True)
        self.t, self.lock, self.s, self.log = target, lock, settings, log
        self.run_id = runs.new_run_id(run_dir)
        self.file = runs.RunFile(self.run_id, run_dir)
        self.stop_flag = threading.Event()
        self.state, self.message = "running", ""
        self.header = None
        self.steps: list[dict] = []
        self.end = None
        self.current = None                     # (lane, tap) being measured

    def view(self) -> dict:
        return runs.view(self.header, self.steps, self.end) if self.header else None

    def run(self) -> None:
        s = self.s
        try:
            with self.lock:
                build = self.t.build()
                board = self.t.telemetry()
                trained = self.t.trained()
            self.header = {"type": "header", "run_id": self.run_id,
                           "stamp": time.strftime("%Y-%m-%d %H:%M"),
                           "build": build, "settings": s, "board": board, "trained": trained}
            self.file.write(self.header)
            self.log(f"run {self.run_id} · {build['rate_mts']} MT/s · drive {s['drive']} Ω · {s['pattern']}")
            with self.lock:
                self.t.restore()                       # pattern goes in at the trained taps
                self.t.set_drive(s["drive"])
                self.t.fill(s["pattern"], s["words"], s["seed"])
            lanes = list(s["lanes"])
            for tap in range(s["taps"]):               # all lanes step together
                if self.stop_flag.is_set():
                    raise _Stopped()
                self.current = (lanes, tap)
                acc = {lane: [0, 0] for lane in lanes}
                with self.lock:
                    self.t.set_tap(lanes, tap)
                    for _ in range(s["repeats"]):
                        for lane, (e, b) in self.t.check(lanes, s["pattern"], s["words"], s["seed"]).items():
                            acc[lane][0] += e
                            acc[lane][1] += b
                    temp = self.t.telemetry().get("temp_c")
                now = round(time.time(), 2)
                for lane in lanes:
                    rec = {"type": "step", "lane": lane, "tap": tap, "errors": acc[lane][0],
                           "bits": acc[lane][1], "temp_c": temp, "t": now}
                    self.steps.append(rec)
                    self.file.write(rec)
            with self.lock:
                self.t.restore()
            for lane in lanes:
                v = self.view()["lanes"][str(lane)]["window"]
                self.log(f"L{lane} window {v['first']}–{v['last']} ({v['taps']} taps, {v['width_ps']:.0f} ps)"
                         if v["taps"] else f"L{lane} no window")
            self.state, self.message = "done", ""
        except _Stopped:
            self.state, self.message = "stopped", "stopped by user"
        except Exception as e:                  # the bench keeps running, the run records why
            self.state, self.message = "error", str(e)
        finally:
            self.current = None
            try:
                with self.lock:
                    self.t.restore()
            except Exception as e:
                self.log(f"restore failed: {e}")
            self.end = {"type": "end", "state": self.state, "message": self.message,
                        "trained": (self.header or {}).get("trained", {})}
            self.file.write(self.end)
            self.file.close()
            self.log(f"run {self.run_id} {self.state}" + (f" ({self.message})" if self.message else ""))


class _Stopped(Exception):
    pass
