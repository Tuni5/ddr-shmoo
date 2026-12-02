"""First contact with the board, before the GUI. Run from the app folder:

    python tools\\probe.py                 # uses ..\\builds\\build_800\\csr.csv and boot.log
    python tools\\probe.py --tap 20        # no boot.log: trained tap of both lanes by hand

Checks, in this order, and stops at the first failure:
  1. identifier in the FPGA == identifier in csr.csv (right bitstream for this build folder)
  2. trained taps known (boot.log or --tap)
  3. write + read 4096 words at the trained taps: 0 errors on both lanes
  4. lane masks: lane 1 to tap 0 -> only lane 1 fails; then the same for lane 0
  5. time per tap, and what a full run will take
Leaves the trained taps set.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from host.target.litex import LitexTarget  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--tap", type=int, help="trained tap of both lanes if there is no boot.log")
ap.add_argument("--words", type=int, default=4096)
a = ap.parse_args()

t = LitexTarget()
ok = True
try:
    b = t.build()
    print(f"1  ident   {b['ident']}")
    if not b["ident_ok"]:
        print("   FAIL  differs from csr.csv:", t.wb.constants.config_identifier)
        sys.exit(1)
    print(f"   {b['board']} · {b['rate_mts']} MT/s · UI {b['ui_ps']} ps")

    tr = t.trained()
    if not tr and a.tap is not None:
        t._trained = {"0": {"tap": a.tap, "bitslip": None}, "1": {"tap": a.tap, "bitslip": None}}
        tr = t.trained()
    print(f"2  trained {tr or '(unknown)'}  from {b['boot_log'] or '--tap'}")
    if not tr:
        print("   FAIL  save the BIOS boot log as boot.log or pass --tap")
        sys.exit(1)

    t.restore()
    t.fill("prbs", a.words, 1)
    res = t.check([0, 1], "prbs", a.words, 1)
    print(f"3  trained taps: L0 {res[0][0]} errors, L1 {res[1][0]} errors of {res[0][1]} bits")
    if res[0][0] or res[1][0]:
        print("   FAIL  errors at the trained taps")
        sys.exit(1)

    for off, keep in ((1, 0), (0, 1)):
        t.set_tap([off], 0)
        res = t.check([0, 1], "prbs", a.words, 1)
        t.restore()
        good = res[keep][0] == 0 and res[off][0] > 0
        ok &= good
        print(f"4  L{off} at tap 0: L{keep} {res[keep][0]} errors, L{off} {res[off][0]} errors  "
              + ("ok" if good else "FAIL  masks or dly_sel do not match"))

    t0 = time.time()
    for _ in range(3):
        t.set_tap([0, 1], 16)
        t.check([0, 1], "prbs", a.words, 1)
    per = (time.time() - t0) / 3
    t.restore()
    print(f"5  {per:.2f} s per tap ({a.words} words) -> about {per * 32:.0f} s per run of 32 taps")
    print("ok" if ok else "FAIL")
finally:
    t.close()
