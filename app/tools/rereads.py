"""ddr-shmoo: write or read errors? Write once, read several times.

Same wrong bits on every read      -> the data was stored wrong (write path).
Different wrong bits on every read -> the errors happen while reading (read side).
Then the same pattern is written a second time and read several times again:
if the stable errors differ between the two writes, the writing itself
fails at random.

Requires: DRAM initialized (BIOS or hostinit.py), bitslips set, no terminal open.
Run from app\\:
  python tools\\rereads.py ..\\builds\\build_2400\\csr.csv --taps 5,5 --reads 5
"""
import argparse
import random
import time

from litex import RemoteClient

BASE = 0x40100000
LANE_MASK = (0x00FF00FF, 0xFF00FF00)
CHUNK = 128


def write_block(bus, addr, data):
    for i in range(0, len(data), CHUNK):
        bus.write(addr + 4 * i, data[i:i + CHUNK])


def read_block(bus, addr, n):
    out = []
    for i in range(0, n, CHUNK):
        out += bus.read(addr + 4 * i, min(CHUNK, n - i))
    return out


def set_tap(bus, lanes, tap):
    r = bus.regs
    r.ddrphy_dly_sel.write(lanes)
    r.ddrphy_rdly_dq_rst.write(1)
    for _ in range(tap):
        r.ddrphy_rdly_dq_inc.write(1)
    r.ddrphy_dly_sel.write(0)


def error_bits(got, exp):
    """Set of wrong bits as (word index, bit number)."""
    s = set()
    for i, (g, e) in enumerate(zip(got, exp)):
        x = g ^ e
        while x:
            lsb = x & -x
            s.add((i, lsb.bit_length() - 1))
            x ^= lsb
    return s


def lane_count(bits, lane):
    m = LANE_MASK[lane]
    return sum(1 for _, b in bits if (m >> b) & 1)


def series(bus, pattern, reads, label):
    write_block(bus, BASE, pattern)
    sets = []
    for k in range(reads):
        e = error_bits(read_block(bus, BASE, len(pattern)), pattern)
        sets.append(e)
        print(f"  {label} read {k + 1}: errors L0={lane_count(e, 0):6d} L1={lane_count(e, 1):6d}")
    always = set.intersection(*sets)
    ever = set.union(*sets)
    pct = 100.0 * len(always) / len(ever) if ever else 0.0
    print(f"  {label} wrong in EVERY read: {len(always)}, in at least one: {len(ever)} -> {pct:.0f} % stable", flush=True)
    return sets, always, ever


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csr_csv")
    p.add_argument("--taps", default="5,5", help="taps L0,L1 (bitslips stay as set)")
    p.add_argument("--words", type=int, default=4096)
    p.add_argument("--reads", type=int, default=5)
    a = p.parse_args()
    t = [int(x) for x in a.taps.split(",")]
    if len(t) == 1:
        t = t * 2

    bus = RemoteClient(csr_csv=a.csr_csv)
    bus.open()
    t0 = time.time()
    set_tap(bus, 0b01, t[0])
    set_tap(bus, 0b10, t[1])
    pattern = [random.Random(7).getrandbits(32) for _ in range(a.words)]
    bits = a.words * 32
    print(f"Taps L0={t[0]} L1={t[1]}, {a.words} words ({bits} bits), {a.reads} reads per write")

    _, always1, ever1 = series(bus, pattern, a.reads, "Write 1,")
    _, always2, ever2 = series(bus, pattern, a.reads, "Write 2,")
    bus.close()

    def share(x, y):
        return 100.0 * len(x) / len(y) if y else 0.0

    print()
    print("Write 1: wrong in EVERY read (stable): %d, wrong in at least one: %d -> %.0f %% stable"
          % (len(always1), len(ever1), share(always1, ever1)))
    print("Write 2: wrong in EVERY read (stable): %d, wrong in at least one: %d -> %.0f %% stable"
          % (len(always2), len(ever2), share(always2, ever2)))
    both = always1 & always2
    print("Stable errors that are the same in both writes: %d (%.0f %% of write 1)"
          % (len(both), share(both, always1)))
    print()
    s1 = share(always1, ever1)
    if not ever1:
        print("Verdict: no errors at these taps.")
    elif s1 >= 80:
        same = share(both, always1)
        if same >= 80:
            print("Verdict: errors are stable across reads and the same after every write -> fixed bits/addresses,"
                  " more likely the write path with a fixed pattern (or memory cells).")
        else:
            print("Verdict: errors are stable across reads but differ from write to write"
                  " -> data is WRITTEN wrong (write path).")
    elif s1 <= 20:
        print("Verdict: errors change with every read -> they happen while READING (read side/read clock).")
    else:
        print("Verdict: mixed -> write and read errors at the same time.")
    print(f"Time: {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
