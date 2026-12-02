"""Fixed numbers of the bench. Everything the GUI may change lives in the run settings."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # ...\ddr-shmoo-dut-S25\app
RUNS_DIR = ROOT / "runs"
UI_DIR = ROOT / "ui"

# The LiteX build this host talks to. csr.csv must come from the same build as the bitstream.
BUILDS_DIR = ROOT.parent / "builds"              # one LiteX build per data rate: build_667 ... build_2400
BUILD_DIR = BUILDS_DIR / "build_800"
CSR_CSV = BUILD_DIR / "csr.csv"
# BIOS boot log with the read-leveling lines; first one found wins.
BOOT_LOGS = (ROOT / "boot.log", BUILD_DIR / "boot.log")

# Notes per data rate shown in the Shmoo tab (memtest result etc.); edit freely.
RATE_NOTES = RUNS_DIR / "rate_notes.json"
SPEC_MTS = 650           # Digilent's rated data rate for the Arty S7

# Board facts the bitstream cannot report.
BOARD = "Arty S7-25"
ODT_FPGA = 40            # IN_TERM=UNTUNED_SPLIT_40 in the stock platform file; change with the build

# Artix-7 / Spartan-7 IDELAYE2 with a 200 MHz IDELAYCTRL reference: 32 taps of 1/(32*2*200 MHz).
TAP_PS = 78.125
TAPS = 32

# DDR3 x16: two byte lanes.
LANES = (0, 1)

# Memory drive strength (MR1 ODS). 34 ohm is what the build's init writes (MR1 = 0x006).
DRIVE_OHMS = (34, 40)

# Words read back per tap.
DEFAULT_WORDS = 4096
MAX_WORDS = 65536

PATTERNS = ("prbs", "walk", "aa55")

# Board telemetry poll (XADC) while idle, seconds.
TELEMETRY_PERIOD_S = 1.0
