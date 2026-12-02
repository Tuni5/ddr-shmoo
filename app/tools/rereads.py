"""ddr-shmoo: Schreib- oder Lesefehler? Einmal schreiben, mehrfach lesen.

Gleiche falsche Bits bei jedem Lesen  -> Daten wurden falsch gespeichert (Schreibpfad).
Andere falsche Bits bei jedem Lesen   -> Fehler entstehen beim Lesen (Leseseite).
Danach wird dasselbe Muster ein zweites Mal geschrieben und wieder mehrfach gelesen:
unterscheiden sich die stabilen Fehler zwischen den beiden Schreibvorgaengen, ist
das Schreiben selbst zufaellig fehlerhaft.

Voraussetzung: DRAM initialisiert (BIOS oder hostinit.py), Bitslips gesetzt, kein Terminal offen.
Aufruf aus app\\:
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
    """Menge der falschen Bits als (Wortindex, Bitnummer)."""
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
        print(f"  {label} Lesen {k + 1}: Fehler L0={lane_count(e, 0):6d} L1={lane_count(e, 1):6d}")
    always = set.intersection(*sets)
    ever = set.union(*sets)
    pct = 100.0 * len(always) / len(ever) if ever else 0.0
    print(f"  {label} falsch in JEDEM Lesen: {len(always)}, in mindestens einem: {len(ever)} -> {pct:.0f} % stabil", flush=True)
    return sets, always, ever


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csr_csv")
    p.add_argument("--taps", default="5,5", help="Taps L0,L1 (Bitslips bleiben wie gesetzt)")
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
    print(f"Taps L0={t[0]} L1={t[1]}, {a.words} Woerter ({bits} Bit), {a.reads} Lesevorgaenge pro Schreiben")

    _, always1, ever1 = series(bus, pattern, a.reads, "Schreiben 1,")
    _, always2, ever2 = series(bus, pattern, a.reads, "Schreiben 2,")
    bus.close()

    def share(x, y):
        return 100.0 * len(x) / len(y) if y else 0.0

    print()
    print("Schreiben 1: falsch in JEDEM Lesen (stabil): %d, falsch in mindestens einem: %d -> %.0f %% stabil"
          % (len(always1), len(ever1), share(always1, ever1)))
    print("Schreiben 2: falsch in JEDEM Lesen (stabil): %d, falsch in mindestens einem: %d -> %.0f %% stabil"
          % (len(always2), len(ever2), share(always2, ever2)))
    both = always1 & always2
    print("Stabile Fehler, die in beiden Schreibvorgaengen gleich sind: %d (%.0f %% von Schreiben 1)"
          % (len(both), share(both, always1)))
    print()
    s1 = share(always1, ever1)
    if not ever1:
        print("Deutung: keine Fehler bei diesen Taps.")
    elif s1 >= 80:
        same = share(both, always1)
        if same >= 80:
            print("Deutung: Fehler sind beim Lesen stabil und bei jedem Schreiben gleich -> feste Bits/Adressen,"
                  " eher Schreibpfad mit festem Muster (oder Speicherzellen).")
        else:
            print("Deutung: Fehler sind beim Lesen stabil, aber von Schreiben zu Schreiben verschieden"
                  " -> Daten werden falsch GESCHRIEBEN (Schreibpfad).")
    elif s1 <= 20:
        print("Deutung: Fehler wechseln bei jedem Lesen -> Fehler entstehen beim LESEN (Leseseite/Lesetakt).")
    else:
        print("Deutung: gemischt -> Schreib- und Lesefehler gleichzeitig.")
    print(f"Dauer: {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
