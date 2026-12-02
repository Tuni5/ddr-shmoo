# ddr-shmoo

DDR3 read margin on a Digilent Arty S7-25 (LiteX/LiteDRAM, 800 MT/s).
For each tap of the read delay (IDELAY, 32 taps of 78 ps) the host reads a pattern back
and counts bit errors per byte lane. Result per run: the read window per lane, its width
in ps and as a share of the bit time, and where training put the sampling point.

The host computes, the GUI only draws. One JSONL file per run in runs\.

## Folder

    D:\VSCode_PHX\ddr-shmoo-dut-S25\
        builds\         one LiteX build per data rate: build_667 … build_2400 (build_800 = default)
        litex\          LiteX sources (never run python -m from here: name clash)
        app\            this project
            host\  ui\  tools\  tests\  runs\  boot.log

## Run on the board (Windows)

    pip install fastapi uvicorn          (LiteX is already installed for litex_server)

1. Vivado Hardware Manager: program builds\build_800\gateware\digilent_arty_s7.bit.
2. Window 1: `python -m litex.tools.litex_server --uart --uart-port COM11 --uart-baudrate 460800`
3. Window 2: `python D:\VSCode_PHX\tools\xterm.py D:\VSCode_PHX\ddr-shmoo-dut-S25\builds\build_800\csr.csv`,
   `reboot`, copy everything from "Read leveling" to the prompt into app\boot.log. Close xterm.py.
4. Window 2: `cd D:\VSCode_PHX\ddr-shmoo-dut-S25\app` and `python tools\probe.py`. Must end with `ok`.
5. `python -m host.server`, open http://127.0.0.1:8770, port LITEX, Connect, Start run.

Port SIM runs the simulator (invented eye, marked "sim" everywhere).

## What the host does to the board

- Read delay of both lanes together (`ddrphy_dly_sel = 0b11`, rst, n × inc).
- Writes and reads 4096 words at main_ram + 16 MiB. The BIOS does not use main_ram.
- Bitslip untouched. Trained taps from boot.log, put back after every run and on disconnect.
- MR1 only for 40 Ω drive: precharge all, MRS 0x004, back to hardware. 34 Ω = build default 0x006.
- No XADC in the build of 26.11.: Board box shows "(no XADC)".

## Layout

    host/server.py        FastAPI, serves ui/index.html, /api/...
    host/sweep.py         one run: fill once, then per tap: set delay, read, count per lane
    host/eye.py           window from error counts: edges, width, center, offset to trained tap
    host/runs.py          JSONL records and the view the GUI draws
    host/target/litex.py  the board via litex_server (CSR names from build\csr.csv of 26.11.)
    host/target/sim.py    simulated board
    tools/probe.py        first contact: ident, trained taps, 0 errors, lane masks, speed
    ui/index.html         Eye · Shmoo · Compare
