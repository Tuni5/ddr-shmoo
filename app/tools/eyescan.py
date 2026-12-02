"""ddr-shmoo: erster Lese-Augen-Scan ueber litex_server (Arty S7-25, 2 Byte-Lanes).

Ablauf:
  1. Zufallsmuster in den DDR schreiben (Schreibpfad bleibt unveraendert).
  2. Fuer jeden der 32 IDELAY-Taps beide Lanes einstellen, zuruecklesen,
     Bitfehler pro Lane zaehlen.
     Schnellmodus: pro Tap erst --probe Woerter lesen. Haben dort beide Lanes
     schon Fehler, ist der Tap fail und wird nicht voll gelesen.
  3. Trainierten Tap wiederherstellen und pruefen.

Voraussetzung: litex_server laeuft, BIOS steht am Prompt (kein Memtest).
Aufruf:
  python eyescan.py D:\\VSCode_PHX\\ddr-shmoo-dut-S25\\builds\\build_800\\csr.csv
Optionen: --words 1024  --restore 20  --out eye.csv  --probe 128 (0 = aus)
"""
import argparse
import csv
import os
import random
import time

from litex import RemoteClient

NTAPS = 32
BASE = 0x40100000                              # 1 MiB hinter Speicheranfang
LANE_MASK = (0x00FF00FF, 0xFF00FF00)           # Lane 0 = DQ[7:0], Lane 1 = DQ[15:8]
CHUNK = 128                                    # Woerter pro Bus-Burst


def popcount(x):
    return bin(x).count("1")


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


def count_errors(got, exp):
    err = [0, 0]
    for g, e in zip(got, exp):
        x = g ^ e
        if x:
            err[0] += popcount(x & LANE_MASK[0])
            err[1] += popcount(x & LANE_MASK[1])
    return err


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csr_csv")
    p.add_argument("--words", type=int, default=1024, help="32-Bit-Woerter pro Messpunkt")
    p.add_argument("--restore", default="20", help="trainierter Tap (BIOS-Log), eine Zahl fuer beide Lanes oder L0,L1 z.B. 18,6")
    p.add_argument("--probe", type=int, default=128, help="Vorab-Woerter pro Tap, 0 = immer voll lesen")
    p.add_argument("--out", default=time.strftime("eye_%Y%m%d-%H%M%S.csv"))
    a = p.parse_args()
    rest = [int(x) for x in a.restore.split(",")]
    if len(rest) == 1:
        rest = rest * 2

    bus = RemoteClient(csr_csv=a.csr_csv)
    bus.open()
    t0 = time.time()

    rnd = random.Random(1)
    pattern = [rnd.getrandbits(32) for _ in range(a.words)]
    bits_per_lane = a.words * 16

    write_block(bus, BASE, pattern)
    print(f"Muster geschrieben: {a.words} Woerter, {bits_per_lane} Bit pro Lane und Tap")
    print("Tap   Fehler L0  Fehler L1")

    rows = []
    for tap in range(NTAPS):
        set_tap(bus, 0b11, tap)
        n = a.words
        if 0 < a.probe < a.words:
            err = count_errors(read_block(bus, BASE, a.probe), pattern)
            if err[0] and err[1]:
                n = a.probe
        if n == a.words:
            err = count_errors(read_block(bus, BASE, a.words), pattern)
        rows.append((tap, err[0], err[1], n * 16))
        mark = "" if n == a.words else f"   (fail nach {n} Woertern)"
        print(f"{tap:3d}  {err[0]:10d} {err[1]:10d}{mark}")

    set_tap(bus, 0b01, rest[0])
    set_tap(bus, 0b10, rest[1])
    ok = read_block(bus, BASE, a.words) == pattern
    bus.close()

    for lane in (0, 1):
        line = "".join("1" if r[1 + lane] == 0 else "0" for r in rows)
        good = [r[0] for r in rows if r[1 + lane] == 0]
        span = f"Taps {good[0]}-{good[-1]} ({len(good)} fehlerfrei)" if good else "kein fehlerfreier Tap"
        print(f"m{lane}: |{line}|  {span}")

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tap", "delay_ps", "errors_lane0", "errors_lane1", "bits_per_lane"])
        for tap, e0, e1, bits in rows:
            w.writerow([tap, round(tap * 78.125, 1), e0, e1, bits])

    print(f"Taps L0={rest[0]} L1={rest[1]} wiederhergestellt: {'OK' if ok else 'FEHLER, im Terminal reboot'}")
    print(f"CSV: {a.out}   Dauer: {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
