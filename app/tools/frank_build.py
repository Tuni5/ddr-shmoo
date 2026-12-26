"""ddr-shmoo: "Frankenstein" build for overclocking beyond the specification.

Calls the stock LiteX target digilent_arty_s7 with two patches at run time
(the LiteX/LiteDRAM libraries stay unchanged):
  1. PLL VCO up to 2400 MHz (-1 part: 1600 MHz, -3: 2133 MHz).
  2. DDR3 latencies beyond DDR3-1866: CL14/CWL10 (JEDEC values for DDR3-2133),
     because LiteDRAM only knows DDR3 latencies up to 1866 MT/s. CL14 is the highest
     value LiteDRAM can program; from 2200 MT/s on this violates tAA (13.75 ns).
Outside the datasheet limits of PLL, clock network, CPU logic and DDR3L chip.
Only for the bonus experiment, not for the main shmoo.

Run in WSL from the build folder, arguments as for the stock target:
  python3 /mnt/d/VSCode_PHX/ddr-shmoo-dut-S25/app/tools/frank_build.py \
      --variant s7-25 --sys-clk-freq 250e6 ...
With BIST and XADC: shmoo_build.py --frank (imports this module).
"""
from litex.soc.cores.clock import xilinx_s7
import litedram.common as ldc

_orig_init = xilinx_s7.S7PLL.__init__


VCO_MAX = 2400e6  # above every 7 series rating (-3: 2133 MHz)


def _frank_init(self, speedgrade=-1, **kw):
    _orig_init(self, speedgrade=-3, **kw)
    self.vco_freq_range = (800e6, VCO_MAX)
    print("### FRANKENSTEIN: S7PLL with VCO range", self.vco_freq_range,
          "(-1 part rated up to 1600 MHz, -3 up to 2133 MHz)")


xilinx_s7.S7PLL.__init__ = _frank_init

_orig_cl_cwl = ldc.get_default_cl_cwl


def _frank_cl_cwl(memtype, tck):
    try:
        return _orig_cl_cwl(memtype, tck)
    except ValueError:
        if memtype == "DDR3":
            print("### FRANKENSTEIN: DDR3 above 1866 MT/s, using CL14/CWL10 (DDR3-2133)")
            return 14, 10
        raise


ldc.get_default_cl_cwl = _frank_cl_cwl

# From 2400 MT/s: write recovery (tWR 15 ns) no longer fits into MR0 (max. 16 clocks).
# MR0-WR is only used for auto-precharge -> turn auto-precharge off, limit MR0-WR to 16.
# The controller still keeps tWR itself (explicit PRECHARGE).
import sys  # noqa: E402
import litedram.init as ldi  # noqa: E402
from litedram.core import controller as ldctrl  # noqa: E402

_sys_clk = 100e6
if "--sys-clk-freq" in sys.argv:
    _sys_clk = float(sys.argv[sys.argv.index("--sys-clk-freq") + 1])
if _sys_clk >= 299e6:
    _orig_ctrl_init = ldctrl.ControllerSettings.__init__

    def _ctrl_init(self, *a, **kw):
        kw["with_auto_precharge"] = False
        _orig_ctrl_init(self, *a, **kw)

    ldctrl.ControllerSettings.__init__ = _ctrl_init
    _orig_round = ldi.round_up_to_mr_value

    def _round(value, table, name):
        try:
            return _orig_round(value, table, name)
        except ValueError:
            if name == "Write recovery":
                print("### FRANKENSTEIN: MR0-WR", value, "-> 16, auto-precharge off")
                return max(table)
            raise

    ldi.round_up_to_mr_value = _round

# As a script: build the stock target. Imported as a module (shmoo_build.py --frank):
# only apply the patches above, the caller builds the target.
if __name__ == "__main__":
    from litex_boards.targets import digilent_arty_s7  # noqa: E402

    digilent_arty_s7.main()
