"""ddr-shmoo: "Frankenstein"-Build fuer Uebertaktung jenseits der Spezifikation.

Ruft das normale LiteX-Ziel digilent_arty_s7 auf, mit zwei Eingriffen zur Laufzeit
(die LiteX-/LiteDRAM-Bibliotheken bleiben unveraendert):
  1. PLL-VCO bis 2400 MHz (-1-Chip: 1600 MHz, -3: 2133 MHz).
  2. DDR3-Latenzen ueber DDR3-1866 hinaus: CL14/CWL10 (JEDEC-Werte fuer DDR3-2133),
     weil LiteDRAM fuer DDR3 nur bis 1866 MT/s Latenzen kennt. CL14 ist das Maximum,
     das LiteDRAM programmieren kann; ab 2200 MT/s ist damit tAA (13,75 ns) verletzt.
Ausserhalb der Datenblattgrenzen von PLL, Taktnetz, CPU-Logik und DDR3L-Chip.
Nur fuer den Bonus-Versuch, nicht fuer den Haupt-Shmoo.

Aufruf in WSL aus dem Build-Ordner, Argumente wie beim normalen Ziel:
  python3 /mnt/d/VSCode_PHX/ddr-shmoo-dut-S25/app/tools/frank_build.py \
      --variant s7-25 --sys-clk-freq 250e6 ...
Mit BIST und XADC: shmoo_build.py --frank (importiert dieses Modul).
"""
from litex.soc.cores.clock import xilinx_s7
import litedram.common as ldc

_orig_init = xilinx_s7.S7PLL.__init__


VCO_MAX = 2400e6  # ueber jeder 7-Series-Angabe (-3: 2133 MHz)


def _frank_init(self, speedgrade=-1, **kw):
    _orig_init(self, speedgrade=-3, **kw)
    self.vco_freq_range = (800e6, VCO_MAX)
    print("### FRANKENSTEIN: S7PLL mit VCO-Bereich", self.vco_freq_range,
          "(-1-Chip spezifiziert bis 1600 MHz, -3 bis 2133 MHz)")


xilinx_s7.S7PLL.__init__ = _frank_init

_orig_cl_cwl = ldc.get_default_cl_cwl


def _frank_cl_cwl(memtype, tck):
    try:
        return _orig_cl_cwl(memtype, tck)
    except ValueError:
        if memtype == "DDR3":
            print("### FRANKENSTEIN: DDR3 ueber 1866 MT/s, nehme CL14/CWL10 (DDR3-2133)")
            return 14, 10
        raise


ldc.get_default_cl_cwl = _frank_cl_cwl

# Ab 2400 MT/s: Write Recovery (tWR 15 ns) passt nicht mehr in MR0 (max. 16 Takte).
# MR0-WR wird nur fuer Auto-Precharge benutzt -> Auto-Precharge aus, MR0-WR auf 16 begrenzen.
# Der Controller haelt tWR weiter selbst ein (explizites PRECHARGE).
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
                print("### FRANKENSTEIN: MR0-WR", value, "-> 16, Auto-Precharge aus")
                return max(table)
            raise

    ldi.round_up_to_mr_value = _round

# Als Skript: normales Ziel bauen. Als Modul importiert (shmoo_build.py --frank):
# nur die Eingriffe oben anwenden, das Ziel baut der Aufrufer.
if __name__ == "__main__":
    from litex_boards.targets import digilent_arty_s7  # noqa: E402

    digilent_arty_s7.main()
