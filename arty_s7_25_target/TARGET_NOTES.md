# ddr-shmoo: target Digilent Arty S7-25 (as of 26 Nov 2026)

Generated with LiteX/LiteDRAM 2026.8 and litex-boards 7e945c8 (2026-11-24), **without Vivado** (`--no-compile`).
The files here are real generator output, not a draft. After the real build, check them against the csr.csv generated then
(addresses move as soon as other options are set).

## Build
```
python3 -m litex_boards.targets.digilent_arty_s7 --variant s7-25 \
  --uart-name crossover+uartbone --uart-baudrate 460800 --l2-size 0 \
  --build --load --csr-csv csr.csv
```
- Other data rate: `--sys-clk-freq` (DDR = 8 × sys_clk; 100e6 → 800 MT/s default, 75e6 → 600 MT/s). Every rate is its own build.
- Change the FPGA ODT: in the platform file, `IN_TERM=UNTUNED_SPLIT_40` on dq/dqs_p/dqs_n to `_50` / `_60` (one build each).
- Host connection: `litex_server --uart --uart-port COMx --uart-baudrate 460800`, then RemoteClient.
- Loading: onboard FT2232HQ (OpenOCD or Vivado). The board is powered over USB.

## Facts from the generated files
| Item | Value |
|---|---|
| FPGA | xc7s25csga324-1 |
| PHY | A7DDRPHY, `SDRAM_PHY_DELAYS 32`, `SDRAM_PHY_MODULES 2`, READ_LEVELING_CAPABLE, IDELAY ref 200 MHz (78 ps/tap) |
| Memory | MT41K128M16 (DDR3L 1.35 V, 256 MB), CL 6, CWL 5 |
| main_ram | 0x40000000, 0x10000000 bytes, no L2 (the host reads directly over uartbone) |
| Bus masters | uartbone, main_ram (no CPU cache effects on host access) |
| Lane masks per 32-bit word | Lane 0 (DQ0–7) 0x00FF00FF, lane 1 (DQ8–15) 0xFF00FF00 |

## Relevant CSRs (from csr.csv)
| Register | Address |
|---|---|
| ddrphy_rst | 0xf0000800 |
| ddrphy_dly_sel | 0xf0000804 (bit mask per lane: 0b01, 0b10, 0b11 = both) |
| ddrphy_rdly_dq_rst | 0xf0000814 |
| ddrphy_rdly_dq_inc | 0xf0000818 |
| ddrphy_rdly_dq_bitslip_rst | 0xf000081c |
| ddrphy_rdly_dq_bitslip | 0xf0000820 |
| sdram_dfii_control | 0xf0002000 |
| sdram_dfii_pi0_command / _issue / _address / _baddress | 0xf0002004 / 08 / 0c / 10 |
| ctrl_reset | 0xf0000000 |

## Mode register 1 (from sdram_phy.h)
- The init writes **MR1 = 0x006**: A1 = 1 → driver RZQ/7 = **34 Ω**; A2 = 1 → RTT_NOM = RZQ/4 = **60 Ω**.
- 40 Ω driver: **MR1 = 0x004** (A1 = 0), RTT_NOM stays.
- MR write through DFII: control = SEL off (software control), pi0_address = value, pi0_baddress = 1, command = RAS|CAS|WE|CS (0x0F), issue = 1; then control back to hardware (SEL).

## Sequence notes for host/target/litex.py
- Both lanes at once: dly_sel = 0b11, rdly_dq_rst, then n × rdly_dq_inc → both lanes at tap n; read once, count errors per lane through the masks (halves the run time).
- Use burst reads (RemoteClient `read(addr, length=…)`), no single accesses; Windows FTDI latency timer at 1 ms.
- Leave the bitslip alone: the BIOS training sets it. After the sweep, restore the trained tap (rst + inc to the trained value, value from the BIOS log).
- Data rate according to Digilent 650 MT/s; the LiteX default of 800 MT/s is above that on purpose.
- The XADC is **not** in the stock build (no xadc in csr.csv). For the board box (temperature, VCCINT) add it to the target: `from litex.soc.cores.xadc import S7SystemMonitor` and `self.xadc = S7SystemMonitor()` (the Arty A7 target does it this way with `--with-xadc`; the Arty S7 target lacks the option).
