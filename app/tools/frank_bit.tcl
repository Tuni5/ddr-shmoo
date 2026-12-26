# ddr-shmoo: write the bitstream of Frankenstein builds from the routed checkpoint.
# Only downgrades the PLL's VCO range check (PDRC-43) to a warning.
# Run from build_XXXX\gateware:
#   vivado.bat -mode batch -nojournal -source D:\VSCode_PHX\ddr-shmoo-dut-S25\app\tools\frank_bit.tcl -log vivado_bit.log
open_checkpoint digilent_arty_s7_route.dcp
set_property SEVERITY {Warning} [get_drc_checks PDRC-43]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
write_bitstream -force digilent_arty_s7.bit
quit
