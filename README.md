# ddr-shmoo

Read-margin characterization of a DDR3L interface on a Digilent **Arty S7-25**
(Spartan-7 XC7S25 −1, Micron MT41K128M16JT-125, LiteX/LiteDRAM soft PHY).

![The board under test, a Digilent Arty S7-25 powered over USB](docs/arty_s7.jpg)

**Built and measured by [Tony Frank](https://tonyfrank.com).** I design, bring up and measure FPGA and memory boards. Got one that doesn't behave? [Write to me](https://tonyfrank.com/#contact).

For every tap of the FPGA read delay (IDELAY, 32 taps) the host writes a random pattern,
reads it back and counts bit errors per byte lane. Repeating that at each data rate from
**667 to 2400 MT/s** gives the read-eye width versus speed: how much timing margin the
interface has at its rated speed, and where and how it breaks when pushed past it.

![Read shmoo, 667–2400 MT/s](docs/shmoo.png)

## Results (one board, room temperature, nominal supply)

| MT/s | Clean read window (worse lane) | Share of bit time | CPU memory test |
|---:|---:|---:|---|
| 667  | 1094 ps | 73 % | pass |
| 800  | 938 ps  | 75 % | pass |
| 933  | 781 ps  | 73 % | pass |
| 1000 | 703 ps  | 70 % | pass |
| 1066 | 625 ps  | 67 % | pass |
| 1200 | 547 ps  | 66 % | pass |
| 1400 | 391 ps  | 55 % | pass |
| 1600 | 312 ps  | 50 % | pass |
| 1800* | 234 ps | 42 % | pass |
| 2000* | 234 ps | 47 % | pass (full 256 MiB) |
| 2200* | 156 ps | 34 % | **fail** (data errors; address test clean) |
| 2400* | closed | – | CPU does not start; host-side init only |

\* above the Spartan-7 PLL limit; built with `app/tools/frank_build.py` (see below).
Datasheet rating of the −1 part for DDR3L: 667 MT/s (DS189).

Key points:

- The window shrinks roughly as *bit time − 300 ps*; that simple model predicts 1200–2200 MT/s within one tap.
- The read eye stays open up to 2200 MT/s; the CPU-driven memory test fails there first, so the limit is the
  controller logic (Vivado reports up to −3.9 ns setup slack), not the eye itself.
- At 2400 MT/s a write-once/read-five-times test shows the read side dominates: 2.2 % of bits wrong per read,
  1.0 % wrong in all five reads.
- This is margin characterization of one sample, not usable headroom: nothing above 667 MT/s is in spec.

Details, method and limits: [sweep summary (3 pages)](docs/ddr-shmoo_sweep_2026-12-02.pdf) ·
[full report (10 pages)](docs/ddr-shmoo_full_report_2026-12-02.pdf).

![Clean window vs. data rate](docs/window_vs_rate.png)

## Repository layout

    app/                  host software
        host/             FastAPI server, sweep logic, eye analysis, board/sim targets
        ui/index.html     GUI: Eye · Shmoo · Compare
        tools/            command-line tools (below)
        tests/            pytest for the eye analysis
        runs/             raw results: eye_<rate>_16k_*.csv, JSONL runs from the GUI
    arty_s7_25_target/    generated CSR map and PHY header of the first build, target notes
    builds/build_<rate>/  per data rate: build_info.json (exact command, LiteX revisions),
                          csr.csv/json, sdram_phy.h, constraints and Vivado reports
                          (timing, utilization, power, DRC). Bitstreams are not in the repo.
    docs/                 figures and the two PDF reports

### Tools (`app/tools`)

| Tool | Purpose |
|---|---|
| `eyescan.py` | 32-tap read-eye scan per lane over the UART bridge; fast mode skips taps that fail early |
| `hostinit.py` | DRAM init and read leveling from the host with the CPU held in reset (used at 2400 MT/s) |
| `rereads.py` | write once, read n times: separates write faults from read-side faults |
| `frank_build.py` | over-spec build wrapper: PLL VCO limit raised, CL/CWL beyond 1866, WR capped at 16 |
| `frank_bit.tcl` | writes the bitstream from the routed checkpoint with DRC PDRC-43 lowered to a warning |
| `probe.py`, `diag.py`, `xterm.py` | first contact, register dump, BIOS console over the bridge |

## Reproduce

Hardware: Arty S7-25, USB only. Software: LiteX (installed with `litex_setup.py`), Vivado 2026.1, Python 3
with `pip install -r app/requirements.txt`.

1. **Generate** (LiteX, here under WSL). Data rate = 8 × `--sys-clk-freq`:

       python3 litex-boards/litex_boards/targets/digilent_arty_s7.py --variant s7-25 \
         --sys-clk-freq 200e6 --uart-name crossover+uartbone --uart-baudrate 460800 \
         --l2-size 0 --build --no-compile-gateware --output-dir builds/build_1600 --csr-csv csr.csv

   Above 1600 MT/s use `app/tools/frank_build.py` with the same arguments.
2. **Implement** in `builds/build_<rate>/gateware`: `vivado -mode batch -source digilent_arty_s7.tcl`
   (over-spec builds: then `vivado -mode batch -source ../../../app/tools/frank_bit.tcl`). Program the `.bit`.
3. **Bridge:** `python -m litex.tools.litex_server --uart --uart-port COMx --uart-baudrate 460800`
4. **Scan** (BIOS has trained and waits at the prompt):

       cd app
       python tools/eyescan.py ../builds/build_1600/csr.csv --words 16384 --out runs/eye_1600_16k_1.csv

   GUI instead: `python -m host.server`, open http://127.0.0.1:8770 (`app/README.md`).

> Running above the FPGA rating is outside the datasheet. It did no harm to this board,
> but it is your board.

## License

MIT, see [LICENSE](LICENSE). LiteX, LiteDRAM and litex-boards are not included; they carry their own licenses.
