from .sim import SimTarget, SIM_RATES, SIM_ODT  # noqa: F401


def open_target(port: str, **kw):
    """"SIM" or "LITEX" / "LITEX:host:port"."""
    if port.upper() == "SIM":
        return SimTarget(**kw)
    if port.upper().startswith("LITEX"):
        from .litex import LitexTarget
        parts = port.split(":")
        host = parts[1] if len(parts) > 1 else "localhost"
        p = int(parts[2]) if len(parts) > 2 else 1234
        return LitexTarget(host=host, port=p, **kw)
    raise ValueError(f"unknown port {port!r}")
