"""ddr-shmoo: diagnoses bus blocks and tap setting. Run only after a fresh reboot.
Usage: python diag.py D:\\VSCode_PHX\\ddr-shmoo-dut-S25\\builds\\build_800\\csr.csv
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
    print(f"{name:42s} {'OK' if bad == 0 else f'{bad}/{n} wrong'}   first word {got[0]:#010x}")
    return bad == 0


def set_tap(lanes, tap):
    r.ddrphy_dly_sel.write(lanes)
    r.ddrphy_rdly_dq_rst.write(1)
    for _ in range(tap):
        r.ddrphy_rdly_dq_inc.write(1)
    r.ddrphy_dly_sel.write(0)


# 1. Single word
bus.write(BASE, 0xA5000000)
check("1. single word write/read", 1)

# 2. Block of 8 words
bus.write(BASE, [0xA5000000 + i for i in range(8)])
check("2. block of 8 words", 8)

# 3. Block of 128 words
bus.write(BASE, [0xA5000000 + i for i in range(128)])
check("3. block of 128 words", 128)

# 4. Read the block of 128 back word by word
got = [bus.read(BASE + 4 * i) for i in range(128)]
bad = sum(g != 0xA5000000 + i for i, g in enumerate(got))
print(f"{'4. block of 128 read word by word':42s} {'OK' if bad == 0 else f'{bad}/128 wrong'}")

# 5. Set tap 20 (should change nothing)
set_tap(0b11, 20)
check("5. after set_tap(20) on both lanes", 128)

# 6. Tap 0, then back to 20
set_tap(0b11, 0)
check("6. at tap 0 (errors expected)", 128)
set_tap(0b11, 20)
check("7. back at tap 20", 128)

bus.close()
