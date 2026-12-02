# ddr-shmoo – Ziel Digilent Arty S7-25 (Stand 26.11.2026)

Erzeugt mit LiteX/LiteDRAM 2026.8 und litex-boards 7e945c8 (2026-11-24), **ohne Vivado** (`--no-compile`).
Die Dateien hier sind echte Generator-Ausgaben, kein Entwurf. Nach dem echten Build gegen die dann erzeugte csr.csv prüfen
(Adressen ändern sich, sobald andere Optionen gesetzt werden).

## Build
```
python3 -m litex_boards.targets.digilent_arty_s7 --variant s7-25 \
  --uart-name crossover+uartbone --uart-baudrate 460800 --l2-size 0 \
  --build --load --csr-csv csr.csv
```
- Andere Datenrate: `--sys-clk-freq` (DDR = 8 × sys_clk; 100e6 → 800 MT/s Standard, 75e6 → 600 MT/s). Jede Rate = eigener Build.
- FPGA-ODT ändern: im Platform-File `IN_TERM=UNTUNED_SPLIT_40` an dq/dqs_p/dqs_n auf `_50` / `_60` (je ein Build).
- Host verbindet: `litex_server --uart --uart-port COMx --uart-baudrate 460800`, dann RemoteClient.
- Laden: Onboard-FT2232HQ (OpenOCD oder Vivado). Board per USB versorgt.

## Fakten aus der Generierung
| Punkt | Wert |
|---|---|
| FPGA | xc7s25csga324-1 |
| PHY | A7DDRPHY, `SDRAM_PHY_DELAYS 32`, `SDRAM_PHY_MODULES 2`, READ_LEVELING_CAPABLE, IDELAY-Ref 200 MHz (78 ps/Tap) |
| Speicher | MT41K128M16 (DDR3L 1,35 V, 256 MB), CL 6, CWL 5 |
| main_ram | 0x40000000, 0x10000000 Byte, kein L2 (Host liest direkt über uartbone) |
| Bus-Master | uartbone, main_ram (keine CPU-Cache-Effekte beim Host-Zugriff) |
| Lane-Masken pro 32-Bit-Wort | Lane 0 (DQ0–7) 0x00FF00FF, Lane 1 (DQ8–15) 0xFF00FF00 |

## Relevante CSRs (aus csr.csv)
| Register | Adresse |
|---|---|
| ddrphy_rst | 0xf0000800 |
| ddrphy_dly_sel | 0xf0000804 (Bitmaske pro Lane: 0b01, 0b10, 0b11 = beide) |
| ddrphy_rdly_dq_rst | 0xf0000814 |
| ddrphy_rdly_dq_inc | 0xf0000818 |
| ddrphy_rdly_dq_bitslip_rst | 0xf000081c |
| ddrphy_rdly_dq_bitslip | 0xf0000820 |
| sdram_dfii_control | 0xf0002000 |
| sdram_dfii_pi0_command / _issue / _address / _baddress | 0xf0002004 / 08 / 0c / 10 |
| ctrl_reset | 0xf0000000 |

## Mode Register 1 (aus sdram_phy.h)
- Init schreibt **MR1 = 0x006**: A1 = 1 → Treiber RZQ/7 = **34 Ω**; A2 = 1 → RTT_NOM = RZQ/4 = **60 Ω**.
- 40 Ω Treiber: **MR1 = 0x004** (A1 = 0), RTT_NOM bleibt.
- MR-Write über DFII: control = SEL aus (Software-Steuerung), pi0_address = Wert, pi0_baddress = 1, command = RAS|CAS|WE|CS (0x0F), issue = 1; danach control wieder auf Hardware (SEL).

## Ablauf-Hinweise für host/target/litex.py
- Beide Lanes gleichzeitig: dly_sel = 0b11, rdly_dq_rst, dann n × rdly_dq_inc → beide Lanes auf Tap n; einmal lesen, Fehler pro Lane über die Masken zählen (halbiert die Laufzeit).
- Burst-Reads benutzen (RemoteClient `read(addr, length=…)`), keine Einzelzugriffe; Windows-FTDI-Latency-Timer auf 1 ms.
- Bitslip nicht anfassen: das BIOS-Training setzt ihn; nach dem Sweep trainierten Tap wiederherstellen (rst + inc auf trainierten Wert, Wert aus dem BIOS-Log).
- Datenrate laut Digilent 650 MT/s; LiteX-Standard 800 MT/s liegt bewusst darüber.
- XADC ist im Standard-Build **nicht** enthalten (kein xadc in csr.csv). Für die Board-Box (Temperatur, VCCINT) im Target ergänzen: `from litex.soc.cores.xadc import S7SystemMonitor` und `self.xadc = S7SystemMonitor()` (so macht es das Arty-A7-Ziel mit `--with-xadc`; beim Arty-S7-Ziel fehlt die Option).
