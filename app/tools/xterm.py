import sys, time, msvcrt
from litex import RemoteClient

bus = RemoteClient(csr_csv=sys.argv[1])
bus.open()
rxtx, rxempty, txfull = (bus.regs.uart_xover_rxtx,
                         bus.regs.uart_xover_rxempty,
                         bus.regs.uart_xover_txfull)
try:
    while True:
        # Board -> Bildschirm
        while not rxempty.read():
            sys.stdout.write(chr(rxtx.read() & 0xff))
        sys.stdout.flush()
        # Tastatur -> Board
        if msvcrt.kbhit():
            c = msvcrt.getwch()
            if c in ("\x00", "\xe0"):      # Sondertasten ignorieren
                msvcrt.getwch(); continue
            if c == "\r": c = "\n"
            while txfull.read(): pass
            rxtx.write(ord(c))
        time.sleep(0.005)
except KeyboardInterrupt:
    bus.close()
