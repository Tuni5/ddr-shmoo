"""ddr-shmoo: DDR3 vom Host aus initialisieren und einmessen, ohne CPU.

Fuer Builds, bei denen die CPU nicht mehr startet (z. B. 2400 MT/s), die UART-Bridge
aber noch antwortet. Ablauf:
  1. CPU im Reset festhalten (ctrl_reset Bit 1), damit sie nicht auf den Bus greift.
  2. PHY-Reset, dann die Init-Sequenz aus software/include/generated/sdram_phy.h
     ueber die DFII-Register abspielen (Reset, CKE, MR2, MR3, MR1, MR0, ZQCL).
  3. Hardware-Steuerung an, Zufallsmuster in den DDR schreiben.
  4. Read Leveling wie im BIOS: fuer jeden Bitslip 0-7 alle 32 Taps beider Lanes
     scannen, pro Lane das breiteste fehlerfreie Fenster waehlen, Mitte setzen.
  5. Mit mehr Woertern pruefen und den eyescan-Befehl mit --restore ausgeben.

Aufruf aus app\\:
  python tools\\hostinit.py ..\\builds\\build_2400\\csr.csv
Danach (CPU bleibt im Reset, Bitslips bleiben gesetzt):
  python tools\\eyescan.py ..\\builds\\build_2400\\csr.csv --words 16384 --restore L0,L1 --out runs\\eye_2400_16k_1.csv
"""
import argparse
import csv
import os
import random
import re
import time

from litex import RemoteClient

BASE = 0x40100000
LANE_MASK = (0x00FF00FF, 0xFF00FF00)
CHUNK = 128
NTAPS = 32
NBITSLIPS = 8
FLAGS = {
    "DFII_CONTROL_SEL": 0x01, "DFII_CONTROL_CKE": 0x02, "DFII_CONTROL_ODT": 0x04, "DFII_CONTROL_RESET_N": 0x08,
    "DFII_COMMAND_CS": 0x01, "DFII_COMMAND_WE": 0x02, "DFII_COMMAND_CAS": 0x04, "DFII_COMMAND_RAS": 0x08,
    "DFII_COMMAND_WRDATA": 0x10, "DFII_COMMAND_RDDATA": 0x20,
}


def flags(expr):
    return sum(FLAGS[f.strip()] for f in expr.split("|"))


def parse_init_sequence(path):
    text = open(path).read()
    body = text[text.index("static inline void init_sequence"):]
    body = body[:body.index("\n}\n")]
    steps = []
    for line in body.splitlines():
        line = line.strip()
        m = re.match(r"sdram_dfii_pi0_address_write\((0x[0-9a-fA-F]+|\d+)\);", line)
        if m:
            steps.append(("addr", int(m.group(1), 0)))
            continue
        m = re.match(r"sdram_dfii_pi0_baddress_write\((\d+)\);", line)
        if m:
            steps.append(("baddr", int(m.group(1))))
            continue
        m = re.match(r"sdram_dfii_control_write\(([A-Z_|]+)\);", line)
        if m:
            steps.append(("control", flags(m.group(1))))
            continue
        m = re.match(r"command_p0\(([A-Z_|]+)\);", line)
        if m:
            steps.append(("command", flags(m.group(1))))
            continue
        m = re.match(r"cdelay\((\d+)\);", line)
        if m:
            steps.append(("delay", int(m.group(1))))
            continue
        m = re.match(r"/\*\s*(.*?)\s*\*/", line)
        if m:
            steps.append(("comment", m.group(1)))
    return steps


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


def count_errors(got, exp):
    err = [0, 0]
    for g, e in zip(got, exp):
        x = g ^ e
        if x:
            err[0] += popcount(x & LANE_MASK[0])
            err[1] += popcount(x & LANE_MASK[1])
    return err


def set_tap(bus, lanes, tap):
    r = bus.regs
    r.ddrphy_dly_sel.write(lanes)
    r.ddrphy_rdly_dq_rst.write(1)
    for _ in range(tap):
        r.ddrphy_rdly_dq_inc.write(1)
    r.ddrphy_dly_sel.write(0)


def set_bitslip(bus, lanes, bitslip):
    r = bus.regs
    r.ddrphy_dly_sel.write(lanes)
    r.ddrphy_rdly_dq_bitslip_rst.write(1)
    for _ in range(bitslip):
        r.ddrphy_rdly_dq_bitslip.write(1)
    r.ddrphy_dly_sel.write(0)


def best_run(errs):
    """Laengster Bereich aufeinanderfolgender Taps ohne Fehler: (start, ende) oder None."""
    best, cur = None, None
    for t, e in enumerate(errs):
        if e == 0:
            cur = (cur[0], t) if cur else (t, t)
            if best is None or cur[1] - cur[0] > best[1] - best[0]:
                best = cur
        else:
            cur = None
    return best


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csr_csv")
    p.add_argument("--words", type=int, default=256, help="Woerter pro Tap beim Einmessen")
    p.add_argument("--verify", type=int, default=4096, help="Woerter fuer die Pruefung am Ende")
    p.add_argument("--out", default=None, help="CSV mit der Leveling-Karte (Standard: runs\\hostinit_<build>.csv)")
    p.add_argument("--init-only", action="store_true",
                   help="nur CPU-Reset und Init-Sequenz, kein Lesen ueber den Host (Einmessen dann mit bist.py level)")
    a = p.parse_args()

    build_dir = os.path.dirname(os.path.abspath(a.csr_csv))
    phy_h = os.path.join(build_dir, "software", "include", "generated", "sdram_phy.h")
    steps = parse_init_sequence(phy_h)
    out = a.out or os.path.join("runs", "hostinit_" + os.path.basename(build_dir) + ".csv")

    bus = RemoteClient(csr_csv=a.csr_csv)
    bus.open()
    r = bus.regs
    t0 = time.time()

    r.ctrl_reset.write(0b10)
    print("CPU im Reset festgehalten (ctrl_reset = 0b10)")

    r.ddrphy_rst.write(1)
    time.sleep(0.01)
    r.ddrphy_rst.write(0)
    time.sleep(0.01)

    print("Init-Sequenz aus", phy_h)
    for kind, val in steps:
        if kind == "comment":
            print("  -", val)
        elif kind == "addr":
            r.sdram_dfii_pi0_address.write(val)
        elif kind == "baddr":
            r.sdram_dfii_pi0_baddress.write(val)
        elif kind == "control":
            r.sdram_dfii_control.write(val)
        elif kind == "command":
            r.sdram_dfii_pi0_command.write(val)
            r.sdram_dfii_pi0_command_issue.write(1)
        elif kind == "delay":
            time.sleep(0.005)
    r.sdram_dfii_control.write(FLAGS["DFII_CONTROL_SEL"] | FLAGS["DFII_CONTROL_CKE"]
                               | FLAGS["DFII_CONTROL_ODT"] | FLAGS["DFII_CONTROL_RESET_N"])
    print("Hardware-Steuerung an")
    if a.init_only:
        bus.close()
        print("Nur Init (--init-only): DRAM initialisiert, nicht eingemessen. Weiter mit bist.py level.")
        return

    rnd = random.Random(1)
    pattern = [rnd.getrandbits(32) for _ in range(max(a.words, a.verify))]
    write_block(bus, BASE, pattern)
    pat = pattern[:a.words]

    # errs[bitslip][lane][tap]
    errs = [[[0] * NTAPS for _ in (0, 1)] for _ in range(NBITSLIPS)]
    print(f"Read Leveling ({a.words} Woerter pro Tap):")
    for bs in range(NBITSLIPS):
        set_bitslip(bus, 0b11, bs)
        for tap in range(NTAPS):
            set_tap(bus, 0b11, tap)
            e = count_errors(read_block(bus, BASE, a.words), pat)
            errs[bs][0][tap], errs[bs][1][tap] = e
    choice = []
    for lane in (0, 1):
        best = None
        for bs in range(NBITSLIPS):
            line = "".join("1" if x == 0 else "0" for x in errs[bs][lane])
            run = best_run(errs[bs][lane])
            info = f"Taps {run[0]}-{run[1]}" if run else "-"
            print(f"  m{lane}, b{bs:02d}: |{line}| {info}")
            if run and (best is None or run[1] - run[0] > best[2][1] - best[2][0]):
                best = (bs, (run[0] + run[1]) // 2, run)
        if best is None:
            print(f"  m{lane}: KEIN Fenster gefunden")
        else:
            print(f"  best: m{lane}, b{best[0]:02d}, Tap {best[1]} (Fenster {best[2][0]}-{best[2][1]})")
        choice.append(best)

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bitslip", "tap", "errors_lane0", "errors_lane1", "bits_per_lane"])
        for bs in range(NBITSLIPS):
            for tap in range(NTAPS):
                w.writerow([bs, tap, errs[bs][0][tap], errs[bs][1][tap], a.words * 16])

    if None in choice:
        bus.close()
        print(f"Kein vollstaendiges Ergebnis. Karte: {out}   Dauer: {time.time() - t0:.1f} s")
        return

    for lane in (0, 1):
        set_bitslip(bus, 1 << lane, choice[lane][0])
        set_tap(bus, 1 << lane, choice[lane][1])
    e = count_errors(read_block(bus, BASE, a.verify), pattern[:a.verify])
    bus.close()
    print(f"Pruefung {a.verify} Woerter: Fehler L0={e[0]} L1={e[1]} -> {'OK' if e == [0, 0] else 'FEHLER'}")
    print(f"Karte: {out}   Dauer: {time.time() - t0:.1f} s")
    print("Weiter mit:")
    print(f"  python tools\\eyescan.py {a.csr_csv} --words 16384 --restore {choice[0][1]},{choice[1][1]} --out runs\\eye_<rate>_16k_1.csv")


if __name__ == "__main__":
    main()
