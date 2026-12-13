"""ddr-shmoo: Arty-S7-Build mit LiteDRAM-BIST und XADC.

Ruft das normale LiteX-Ziel digilent_arty_s7 auf, mit drei Eingriffen zur Laufzeit
(LiteX-/LiteDRAM-Bibliotheken und das Ziel selbst bleiben unveraendert):
  1. add_sdram(..., with_bist=True): Hardware-Mustergenerator und -pruefer am DRAM-Port
     (sdram_generator_*, sdram_checker_*). Testet mit voller Controller-Geschwindigkeit,
     ohne CPU und ohne UART im Datenpfad.
  2. XADC (S7SystemMonitor): Chiptemperatur, VCCINT, VCCAUX, VCCBRAM (xadc_*).
  3. Ident "ddr-shmoo on Arty S7 with BIST and XADC" (ohne Komma, LiteX verbietet es),
     damit Bitstream und csr.csv unterscheidbar sind.
  4. False paths ab den statischen BIST-Konfigurationsregistern (siehe unten).
Mit --frank zusaetzlich die Eingriffe aus frank_build.py (PLL ueber Spezifikation, CL14/CWL10),
noetig ab 1800 MT/s.

Aufruf in WSL aus einem leeren Build-Ordner, Argumente wie beim normalen Ziel:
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
    import frank_build  # noqa: E402,F401  (wendet die Frankenstein-Eingriffe beim Import an)

from litex.soc.integration import soc as litex_soc  # noqa: E402
from litex.soc.cores.xadc import S7SystemMonitor  # noqa: E402

from litex_boards.targets import digilent_arty_s7 as target  # noqa: E402

IDENT = "ddr-shmoo on Arty S7 with BIST and XADC"

# 1. BIST
_orig_add_sdram = litex_soc.LiteXSoC.add_sdram


@functools.wraps(_orig_add_sdram)
def _add_sdram(self, *args, **kwargs):
    kwargs.setdefault("with_bist", True)
    print("### ddr-shmoo: add_sdram mit BIST")
    return _orig_add_sdram(self, *args, **kwargs)


litex_soc.LiteXSoC.add_sdram = _add_sdram

# 3. Ident (BaseSoC uebergibt ident="LiteX SoC on Arty S7"). Ersetzt wird beim Eintragen
# des Identifiers, nicht in SoCCore.__init__: LiteX liest dessen Argumente per
# inspect.getfullargspec aus, ein Wrapper dort laesst sonst das ROM verschwinden.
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
    print("### ddr-shmoo: XADC (S7SystemMonitor) eingebaut")
    # BIST-Konfigurationsregister (base, end, length, random) stellt der Host nur, solange der
    # BIST steht; waehrend eines Laufs sind sie konstant. Die Pfade von dort durch die
    # Adressrechnung sind deshalb keine echten Einzyklus-Pfade. Ohne diese Ausnahme meldet
    # Vivado schon bei 800 MT/s WNS -0,22 ns (Build 02.12.2026, alle Fehlpfade ab
    # sdram_checker_end_storage_reg) und verdeckt die echten Pfade.
    for unit in ("generator", "checker"):
        for reg in ("base", "end", "length", "random"):
            self.platform.add_platform_command(
                "set_false_path -from [get_cells -hierarchical -filter {{NAME =~ main_sdram_%s_%s_storage_reg*}}]"
                % (unit, reg))
    print("### ddr-shmoo: BIST-Konfigurationsregister als false path")


target.BaseSoC.__init__ = _base_init

if __name__ == "__main__":
    target.main()
