"""ddr-shmoo: Diagnose Bus-Bloecke und Tap-Verstellung. Nur nach frischem reboot starten.
Aufruf: python diag.py D:\\VSCode_PHX\\ddr-shmoo-dut-S25\\builds\\build_800\\csr.csv
"""
import sys
from litex import RemoteClient

BASE = 0x40100000
bus = RemoteClient(csr_csv=sys.argv[1])
bus.open()
r = bus.regs


def check(name, n):
    got = bus.read(BASE, n) if n > 1 else [bus.read(BASE)]
    exp = [0xA5000000 + i for i in range(n)]
    bad = sum(g != e for g, e in zip(got, exp))
    print(f"{name:42s} {'OK' if bad == 0 else f'{bad}/{n} falsch'}   erstes Wort {got[0]:#010x}")
    return bad == 0


def set_tap(lanes, tap):
    r.ddrphy_dly_sel.write(lanes)
    r.ddrphy_rdly_dq_rst.write(1)
    for _ in range(tap):
        r.ddrphy_rdly_dq_inc.write(1)
    r.ddrphy_dly_sel.write(0)


# 1. Einzelwort
bus.write(BASE, 0xA5000000)
check("1. Einzelwort schreiben/lesen", 1)

# 2. Block 8 Woerter
bus.write(BASE, [0xA5000000 + i for i in range(8)])
check("2. Block 8 Woerter", 8)

# 3. Block 128 Woerter
bus.write(BASE, [0xA5000000 + i for i in range(128)])
check("3. Block 128 Woerter", 128)

# 4. Block 128 einzeln zuruecklesen
got = [bus.read(BASE + 4 * i) for i in range(128)]
bad = sum(g != 0xA5000000 + i for i, g in enumerate(got))
print(f"{'4. Block 128 Wort fuer Wort gelesen':42s} {'OK' if bad == 0 else f'{bad}/128 falsch'}")

# 5. Tap auf 20 setzen (sollte nichts aendern)
set_tap(0b11, 20)
check("5. nach set_tap(20) beide Lanes", 128)

# 6. Tap 0, dann zurueck auf 20
set_tap(0b11, 0)
check("6. bei Tap 0 (Fehler erwartet)", 128)
set_tap(0b11, 20)
check("7. zurueck auf Tap 20", 128)

bus.close()
