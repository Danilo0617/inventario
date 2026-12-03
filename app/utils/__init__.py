"""Utilidades de formateo de números, moneda y fechas."""

from datetime import datetime, timezone


def format_number(value: float | int | None, decimals: int = 2) -> str:
    """Formatea un número con separador de miles ',' y punto decimal '.' (estilo GT/US)."""
    num = float(value or 0)
    if decimals <= 0:
        return f"{round(num):,}"
    formatted = f"{num:,.{decimals}f}"
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted


def format_currency(value: float | int | None) -> str:
    """Formatea un monto monetario siempre con 2 decimales."""
    num = float(value or 0)
    return f"{num:,.2f}"


def ensure_utc(dt: datetime) -> datetime:
    """Garantiza que un datetime sea timezone-aware en UTC (SQLite devuelve naive)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_datetime(dt: datetime | None, fmt: str = "%d/%m/%Y %H:%M") -> str:
    """Formatea una fecha/hora normalizada a UTC."""
    if dt is None:
        return "-"
    return ensure_utc(dt).strftime(fmt)
