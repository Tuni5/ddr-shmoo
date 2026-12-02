# ddr-shmoo: Bitstream fuer Frankenstein-Builds aus dem gerouteten Checkpoint schreiben.
# Stuft nur die VCO-Bereichspruefung der PLL (PDRC-43) zur Warnung herab.
# Aufruf aus build_XXXX\gateware:
#   vivado.bat -mode batch -nojournal -source D:\VSCode_PHX\ddr-shmoo-dut-S25\app\tools\frank_bit.tcl -log vivado_bit.log
open_checkpoint digilent_arty_s7_route.dcp
set_property SEVERITY {Warning} [get_drc_checks PDRC-43]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
write_bitstream -force digilent_arty_s7.bit
quit
