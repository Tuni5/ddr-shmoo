"""ddr-shmoo: Messungen mit dem LiteDRAM-BIST (Hardware-Generator und -Pruefer), ohne CPU im Datenpfad.

Braucht einen Build aus shmoo_build.py (csr.csv mit sdram_generator_*, sdram_checker_*, xadc_*).
Der BIST schreibt und liest mit voller Controller-Geschwindigkeit; der Host stellt nur Register.
Gezaehlt werden fehlerhafte Port-Woerter (128 Bit = 8 Bytes pro Lane), keine Einzelbits.

Befehle (aus app\\, litex_server laeuft, BIOS am Prompt, kein Terminal offen):
  python tools\\bist.py ..\\builds\\bist_800\\csr.csv info
      Ident, XADC (Temperatur, VCCINT, VCCAUX, VCCBRAM), BIST vorhanden?
  python tools\\bist.py ..\\builds\\bist_800\\csr.csv memtest --restore 20 --mib 64 --loops 3
      Volllast-Test: Generator schreibt, Pruefer liest; Fehlerwoerter und GB/s.
      Bei 2200 MT/s die Trennfrage: scheitert der Controller (BIST KO) oder die CPU (BIST OK)?
  python tools\\bist.py ..\\builds\\bist_800\\csr.csv scan --restore 20 --mib 4
      Leseauge pro Lane: Muster einmal schreiben (trainierte Taps), dann je Lane Tap 0-31,
      die andere Lane bleibt trainiert. CSV nach runs\\bist_<MT/s>_<Zeit>.csv (die GUI liest sie).
  python tools\\bist.py ..\\builds\\bist_2200\\csr.csv level --restore 2,13 --bitslip 6,0
      Einmessen nur mit dem BIST, fuer Builds, deren CPU nicht startet und bei denen Host-Lesen
      haengt (vorher: hostinit.py ... --init-only). Je Lane alle Bitslips 0-7 x Taps 0-31, die andere
      Lane steht dabei auf --restore/--bitslip (Startwert, z. B. aus einem frueheren Build).
      Der BIST zaehlt Fehler nur ueber beide Lanes zusammen: stimmt der Startwert der anderen
      Lane nicht, findet die Suche nichts; dann mit dem gefundenen Wert der anderen Lane wiederholen.

--restore: trainierte Taps aus dem BIOS (best-Zeilen), eine Zahl fuer beide Lanes oder L0,L1.
Der Bitslip bleibt, wie das BIOS ihn gesetzt hat.
"""
import argparse
import csv
import os
import time

from litex import RemoteClient

NTAPS = 32
TAP_PS = 78.125
PORT_BYTES = 16                   # 128-Bit-Port bei x16 und 1:4
BASE = 0x01000000                 # DRAM-Byteadresse (relativ zum DRAM-Anfang), 16 MiB hinein
TIMEOUT_S = 10.0


class Bist:
    def __init__(self, csr_csv):
        self.bus = RemoteClient(csr_csv=csr_csv)
        self.bus.open()
        self.r = self.bus.regs
        c = self.bus.constants
        self.sys_clk = c.config_clock_frequency
        self.rate = int(round(self.sys_clk * 8 / 1e6))
        self.ident_csv = getattr(c, "config_identifier", "")
        for need in ("sdram_generator_start", "sdram_checker_errors"):
            if not hasattr(self.r, need):
                raise SystemExit(f"{need} fehlt in der csr.csv: kein BIST-Build (shmoo_build.py)")

    def close(self):
        self.bus.close()

    # --- Board ---------------------------------------------------------------------------------
    def ident(self):
        chars = self.bus.read(self.bus.bases.identifier_mem, 128)
        s = ""
        for ch in chars:
            if ch & 0xFF == 0:
                break
            s += chr(ch & 0xFF)
        return s

    def xadc(self):
        r = self.r
        if not hasattr(r, "xadc_temperature"):
            return {}
        return {"temp_c": round(r.xadc_temperature.read() * 503.975 / 4096 - 273.15, 2),
                "vccint": round(r.xadc_vccint.read() * 3 / 4096, 4),
                "vccaux": round(r.xadc_vccaux.read() * 3 / 4096, 4),
                "vccbram": round(r.xadc_vccbram.read() * 3 / 4096, 4)}

    def set_tap(self, lane_mask, tap):
        r = self.r
        r.ddrphy_dly_sel.write(lane_mask)
        r.ddrphy_rdly_dq_rst.write(1)
        for _ in range(tap):
            r.ddrphy_rdly_dq_inc.write(1)
        r.ddrphy_dly_sel.write(0)

    def set_bitslip(self, lane_mask, bitslip):
        r = self.r
        r.ddrphy_dly_sel.write(lane_mask)
        r.ddrphy_rdly_dq_bitslip_rst.write(1)
        for _ in range(bitslip):
            r.ddrphy_rdly_dq_bitslip.write(1)
        r.ddrphy_dly_sel.write(0)

    def restore(self, taps, bitslips=None):
        if bitslips is not None:
            self.set_bitslip(0b01, bitslips[0])
            self.set_bitslip(0b10, bitslips[1])
        self.set_tap(0b01, taps[0])
        self.set_tap(0b10, taps[1])

    # --- BIST ----------------------------------------------------------------------------------
    def _run(self, unit, nbytes, random_data=True):
        u = getattr(self.r, f"sdram_{unit}_reset"), getattr(self.r, f"sdram_{unit}_base"), \
            getattr(self.r, f"sdram_{unit}_end"), getattr(self.r, f"sdram_{unit}_length"), \
            getattr(self.r, f"sdram_{unit}_random"), getattr(self.r, f"sdram_{unit}_start"), \
            getattr(self.r, f"sdram_{unit}_done"), getattr(self.r, f"sdram_{unit}_ticks")
        reset, base, end, length, random, start, done, ticks = u
        reset.write(1)
        reset.write(0)
        base.write(BASE)
        end.write(BASE + nbytes)
        length.write(nbytes)
        random.write(1 if random_data else 0)          # Feld data = Bit 0, addr = Bit 1 (sequentiell)
        start.write(1)
        t0 = time.time()
        while not done.read():
            if time.time() - t0 > TIMEOUT_S:
                return None                              # haengt
        t = ticks.read()
        err = self.r.sdram_checker_errors.read() if unit == "checker" else 0
        return {"ticks": t, "seconds": t / self.sys_clk, "errors": err,
                "gbps": nbytes / (t / self.sys_clk) / 1e9 if t else None}

    def write(self, nbytes):
        return self._run("generator", nbytes)

    def check(self, nbytes):
        return self._run("checker", nbytes)


def parse_taps(s):
    t = [int(x) for x in s.split(",")]
    return t * 2 if len(t) == 1 else t


def cmd_info(b, a):
    ident = b.ident()
    print(f"Ident     {ident}")
    print(f"csr.csv   {b.ident_csv}  ({'passt' if ident == b.ident_csv else 'PASST NICHT: falscher Bitstream oder Build-Ordner'})")
    print(f"Rate      {b.rate} MT/s (sys {b.sys_clk / 1e6:g} MHz)")
    x = b.xadc()
    if x:
        print(f"XADC      {x['temp_c']:.1f} °C · VCCINT {x['vccint']:.3f} V · VCCAUX {x['vccaux']:.3f} V · VCCBRAM {x['vccbram']:.3f} V")
    else:
        print("XADC      fehlt")
    print("BIST      vorhanden")


def cmd_memtest(b, a):
    taps = parse_taps(a.restore)
    b.restore(taps, parse_taps(a.bitslip) if a.bitslip else None)
    nbytes = a.mib << 20
    print(f"{b.rate} MT/s · {a.mib} MiB ab DRAM+0x{BASE:08x} · Taps L0={taps[0]} L1={taps[1]} · {b.xadc().get('temp_c', '–')} °C")
    bad = 0
    for i in range(a.loops):
        w = b.write(nbytes)
        if w is None:
            print(f"Lauf {i + 1}: Generator haengt (kein done nach {TIMEOUT_S:.0f} s)")
            bad += 1
            break
        c = b.check(nbytes)
        if c is None:
            print(f"Lauf {i + 1}: Pruefer haengt (kein done nach {TIMEOUT_S:.0f} s)")
            bad += 1
            break
        words = nbytes // PORT_BYTES
        print(f"Lauf {i + 1}: {c['errors']} von {words} Woertern falsch · schreiben {w['gbps']:.2f} GB/s · lesen {c['gbps']:.2f} GB/s")
        bad += c["errors"] > 0
    print("BIST OK" if bad == 0 else "BIST FEHLER")


def cmd_scan(b, a):
    taps = parse_taps(a.restore)
    b.restore(taps, parse_taps(a.bitslip) if a.bitslip else None)
    nbytes = a.mib << 20
    words = nbytes // PORT_BYTES
    w = b.write(nbytes)
    if w is None:
        raise SystemExit("Generator haengt, Scan abgebrochen")
    c = b.check(nbytes)
    print(f"{b.rate} MT/s · {words} Woerter pro Tap und Lane · Kontrolle an den trainierten Taps: {c['errors'] if c else 'haengt'} Fehler")
    if c is None or c["errors"]:
        print("WARNUNG: schon an den trainierten Taps Fehler, --restore pruefen")
    rows = {t: [None, None, None] for t in range(NTAPS)}
    t0 = time.time()
    for lane in (0, 1):
        print(f"Lane {lane}: Tap 0-31 (Lane {1 - lane} bleibt auf Tap {taps[1 - lane]})")
        for tap in range(NTAPS):
            b.set_tap(1 << lane, tap)
            c = b.check(nbytes)
            if c is None:
                print(f"  Tap {tap:2d}: Pruefer haengt, Abbruch")
                b.restore(taps)
                raise SystemExit(1)
            rows[tap][lane] = c["errors"]
            rows[tap][2] = b.xadc().get("temp_c")
            print(f"  Tap {tap:2d}: {c['errors']:9d}")
        b.set_tap(1 << lane, taps[lane])
    b.restore(taps)
    c = b.check(nbytes)
    ok = c is not None and c["errors"] == 0
    out = a.out or os.path.join("runs", time.strftime(f"bist_{b.rate}_%Y%m%d-%H%M%S.csv"))
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["tap", "delay_ps", "errwords_lane0", "errwords_lane1", "words_per_lane", "temp_c"])
        for tap in range(NTAPS):
            e0, e1, temp = rows[tap]
            wr.writerow([tap, round(tap * TAP_PS, 1), e0, e1, words, temp])
    for lane in (0, 1):
        good = [t for t in range(NTAPS) if rows[t][lane] == 0]
        line = "".join("1" if rows[t][lane] == 0 else "0" for t in range(NTAPS))
        span = f"Taps {good[0]}-{good[-1]} ({len(good)} fehlerfrei)" if good else "kein fehlerfreier Tap"
        print(f"m{lane}: |{line}|  {span}")
    print(f"Taps L0={taps[0]} L1={taps[1]} wiederhergestellt: {'OK' if ok else 'FEHLER, im Terminal reboot'}")
    print(f"CSV: {out}   Dauer: {time.time() - t0:.1f} s")


def best_run(errs):
    best, cur = None, None
    for t, e in enumerate(errs):
        if e == 0:
            cur = (cur[0], t) if cur else (t, t)
            if best is None or cur[1] - cur[0] > best[1] - best[0]:
                best = cur
        else:
            cur = None
    return best


def cmd_level(b, a):
    taps = parse_taps(a.restore)
    bss = parse_taps(a.bitslip)
    b.restore(taps, bss)
    nbytes = a.kib << 10
    t0 = time.time()
    w = b.write(nbytes)
    if w is None:
        raise SystemExit("Generator haengt: Controller antwortet bei dieser Rate nicht")
    c = b.check(nbytes)
    if c is None:
        raise SystemExit("Pruefer haengt: Controller antwortet bei dieser Rate nicht")
    words = nbytes // PORT_BYTES
    print(f"{b.rate} MT/s · BIST laeuft · Startwerte L0 b{bss[0]:02d} Tap {taps[0]}, L1 b{bss[1]:02d} Tap {taps[1]}: "
          f"{c['errors']} von {words} Woertern falsch")
    found = [None, None]
    rows = []
    for lane in (0, 1):
        other = 1 - lane
        print(f"Lane {lane} (Lane {other} fest auf b{bss[other]:02d} Tap {taps[other]}):")
        best = None
        for bs in range(8):
            b.set_bitslip(1 << lane, bs)
            errs = []
            for tap in range(NTAPS):
                b.set_tap(1 << lane, tap)
                c = b.check(nbytes)
                if c is None:
                    print(f"  b{bs:02d} Tap {tap}: Pruefer haengt, Abbruch")
                    raise SystemExit(1)
                errs.append(c["errors"])
                rows.append((lane, bs, tap, c["errors"], words))
            run = best_run(errs)
            line = "".join("1" if e == 0 else "0" for e in errs)
            print(f"  m{lane}, b{bs:02d}: |{line}| {f'Taps {run[0]}-{run[1]}' if run else '-'}  (min {min(errs)} Fehler)")
            if run and (best is None or run[1] - run[0] > best[2][1] - best[2][0]):
                best = (bs, (run[0] + run[1]) // 2, run)
        # this lane back to its start value before scanning the other lane
        b.set_bitslip(1 << lane, bss[lane])
        b.set_tap(1 << lane, taps[lane])
        if best:
            print(f"  best: m{lane}, b{best[0]:02d}, Tap {best[1]} (Fenster {best[2][0]}-{best[2][1]})")
        else:
            print(f"  m{lane}: kein fehlerfreies Fenster (Startwert der anderen Lane pruefen)")
        found[lane] = best
    out = a.out or os.path.join("runs", time.strftime(f"bistlevel_{b.rate}_%Y%m%d-%H%M%S.csv"))
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["lane", "bitslip", "tap", "errwords", "words"])
        wr.writerows(rows)
    if None in found:
        print(f"Karte: {out}   Dauer: {time.time() - t0:.1f} s")
        return
    nb, nt = [found[0][0], found[1][0]], [found[0][1], found[1][1]]
    b.restore(nt, nb)
    c = b.check(nbytes)
    print(f"Gesetzt: L0 b{nb[0]:02d} Tap {nt[0]}, L1 b{nb[1]:02d} Tap {nt[1]} -> Pruefung: "
          f"{'haengt' if c is None else str(c['errors']) + ' Fehler'}")
    print(f"Karte: {out}   Dauer: {time.time() - t0:.1f} s")
    print("Weiter mit:")
    print(f"  python tools\\bist.py {a.csr_csv} memtest --restore {nt[0]},{nt[1]} --bitslip {nb[0]},{nb[1]} --mib 16")
    print(f"  python tools\\bist.py {a.csr_csv} scan --restore {nt[0]},{nt[1]} --bitslip {nb[0]},{nb[1]}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csr_csv")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    m = sub.add_parser("memtest")
    m.add_argument("--restore", required=True)
    m.add_argument("--bitslip", help="Bitslip L0,L1 setzen (nur nach hostinit/level noetig)")
    m.add_argument("--mib", type=int, default=64)
    m.add_argument("--loops", type=int, default=3)
    s = sub.add_parser("scan")
    s.add_argument("--restore", required=True)
    s.add_argument("--bitslip", help="Bitslip L0,L1 setzen (nur nach hostinit/level noetig)")
    s.add_argument("--mib", type=int, default=4, help="MiB pro Tap (4 MiB = 262 144 Woerter)")
    s.add_argument("--out")
    lv = sub.add_parser("level")
    lv.add_argument("--restore", required=True, help="Startwert Taps L0,L1")
    lv.add_argument("--bitslip", required=True, help="Startwert Bitslips L0,L1")
    lv.add_argument("--kib", type=int, default=256, help="KiB pro Messpunkt")
    lv.add_argument("--out")
    a = p.parse_args()
    b = Bist(a.csr_csv)
    try:
        {"info": cmd_info, "memtest": cmd_memtest, "scan": cmd_scan, "level": cmd_level}[a.cmd](b, a)
    finally:
        b.close()


if __name__ == "__main__":
    main()
