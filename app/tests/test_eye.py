from host.eye import window
from host.target.litex import trained_from_log

def test_window_widest():
    w = window([5, 0, 0, 3, 0, 0, 0, 0, 9], 78.125, 1250, trained=5)
    assert (w.first, w.last, w.taps, w.center, w.offset) == (4, 7, 4, 5.5, -0.5)

def test_window_none():
    assert window([1, 2, None, 3], 78.125, 1250).taps == 0

LOG = """Read leveling:
  m0, b02: |11111111111100000000000000000000| delays: 06+-06
  m0, b03: |00000000000000111111111111110000| delays: 20+-06
  best: m0, b03 delays: 20+-06
  m1, b02: |11111111111100000000000000000000| delays: 06+-06
  m1, b03: |00000000000000111111111111100000| delays: 20+-06
  best: m1, b03 delays: 20+-06
"""

def test_bios_best():
    t = trained_from_log("old boot\nRead leveling:\n  best: m0, b02 delays: 05+-05\n" + LOG)
    assert t["0"]["tap"] == 20 and t["0"]["bitslip"] == 3 and t["1"]["tap"] == 20

def test_bios_scan_only():
    t = trained_from_log("\n".join(l for l in LOG.splitlines() if "best" not in l))
    assert t["0"]["bitslip"] == 3 and t["1"]["tap"] == 20
