"""ddr-shmoo: Arty S7 build with LiteDRAM BIST and XADC.

Calls the stock LiteX target digilent_arty_s7 with these patches at run time
(the LiteX/LiteDRAM libraries and the target itself stay unchanged):
  1. add_sdram(..., with_bist=True): hardware pattern generator and checker at the DRAM port
     (sdram_generator_*, sdram_checker_*). Tests at full controller speed,
     with no CPU and no UART in the data path.
  2. XADC (S7SystemMonitor): die temperature, VCCINT, VCCAUX, VCCBRAM (xadc_*).
  3. Ident "ddr-shmoo on Arty S7 with BIST and XADC" (no comma, LiteX forbids it),
     so bitstream and csr.csv can be told apart.
  4. False paths from the static BIST configuration registers (see below).
With --frank also the patches from frank_build.py (PLL beyond its rating, CL14/CWL10),
needed from 1800 MT/s.

Run in WSL from an empty build folder, arguments as for the stock target:
  python3 /mnt/d/VSCode_PHX/ddr-shmoo-dut-S25/app/tools/shmoo_build.py \\
      --variant s7-25 --sys-clk-freq 100e6 --uart-name crossover+uartbone \\
      --uart-baudrate 2000000 --l2-size 0 --build --no-compile-gateware \\
      --output-dir . --csr-csv csr.csv  [--frank]
"""
import functools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

if "--frank" in sys.argv:
    sys.argv.remove("--frank")
    sys.path.insert(0, HERE)
    import frank_build  # noqa: E402,F401  (applies the Frankenstein patches on import)

from litex.soc.integration import soc as litex_soc  # noqa: E402
from litex.soc.cores.xadc import S7SystemMonitor  # noqa: E402

from litex_boards.targets import digilent_arty_s7 as target  # noqa: E402

IDENT = "ddr-shmoo on Arty S7 with BIST and XADC"

# 1. BIST
_orig_add_sdram = litex_soc.LiteXSoC.add_sdram


@functools.wraps(_orig_add_sdram)
def _add_sdram(self, *args, **kwargs):
    kwargs.setdefault("with_bist", True)
    print("### ddr-shmoo: add_sdram with BIST")
    return _orig_add_sdram(self, *args, **kwargs)


litex_soc.LiteXSoC.add_sdram = _add_sdram

# 3. Ident (BaseSoC passes ident="LiteX SoC on Arty S7"). It is replaced when the identifier
# is registered, not in SoCCore.__init__: LiteX reads that function's arguments with
# inspect.getfullargspec, and a wrapper there makes the ROM disappear.
_orig_add_identifier = litex_soc.LiteXSoC.add_identifier


@functools.wraps(_orig_add_identifier)
def _add_identifier(self, name="identifier", identifier="LiteX SoC", **kwargs):
    if str(identifier).startswith("LiteX SoC on Arty S7"):
        identifier = IDENT
    return _orig_add_identifier(self, name=name, identifier=identifier, **kwargs)


litex_soc.LiteXSoC.add_identifier = _add_identifier

# 2. XADC
_orig_base_init = target.BaseSoC.__init__


@functools.wraps(_orig_base_init)
def _base_init(self, *args, **kwargs):
    _orig_base_init(self, *args, **kwargs)
    self.xadc = S7SystemMonitor()
    print("### ddr-shmoo: XADC (S7SystemMonitor) added")
    # The host only sets the BIST configuration registers (base, end, length, random) while the
    # BIST is idle; during a run they are constant. The paths from there through the address
    # arithmetic are therefore not real single-cycle paths. Without this exception Vivado
    # reports WNS -0.22 ns at 800 MT/s already (build of 2 Dec 2026, all failing paths from
    # sdram_checker_end_storage_reg) and hides the real ones.
    for unit in ("generator", "checker"):
        for reg in ("base", "end", "length", "random"):
            self.platform.add_platform_command(
                "set_false_path -from [get_cells -hierarchical -filter {{NAME =~ main_sdram_%s_%s_storage_reg*}}]"
                % (unit, reg))
    print("### ddr-shmoo: BIST configuration registers as false paths")


target.BaseSoC.__init__ = _base_init

if __name__ == "__main__":
    target.main()
