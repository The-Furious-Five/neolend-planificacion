"""Cálculos financieros compartidos (para que todos den el MISMO número)."""


def cuota_francesa(monto: float, tasa_mensual: float, plazo_meses: int) -> float:
    """Cuota fija (sistema francés). Redondeada a 2 decimales."""
    if plazo_meses <= 0:
        raise ValueError("plazo_meses debe ser > 0")
    if tasa_mensual == 0:
        return round(monto / plazo_meses, 2)
    r = tasa_mensual
    return round(monto * r / (1 - (1 + r) ** (-plazo_meses)), 2)


def cuota_francesa_exacta(monto: float, tasa_mensual: float, plazo_meses: int) -> float:
    """Igual que cuota_francesa pero sin redondeo (para features del modelo)."""
    if tasa_mensual == 0:
        return monto / plazo_meses
    r = tasa_mensual
    return monto * r / (1 - (1 + r) ** (-plazo_meses))
