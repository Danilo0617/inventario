from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.movement import MovementOut
from app.schemas.product import StockStatus

ReportTab = Literal["Ingreso", "Salida", "Diferencia"]


class DifferenceItem(BaseModel):
    """Balance de entradas, salidas, área (m²), stock actual y valorización por producto."""

    product_id: int
    code: str
    product_name: str
    unit_abbr: str
    qty_in: float
    qty_out: float
    qty_diff: float
    area_in: float = 0.0
    area_out: float = 0.0
    area_diff: float = 0.0
    stock_actual: float
    avg_cost: float
    stock_value: float


class ReportResponse(BaseModel):
    """Respuesta estructurada de reportes para la API."""

    tab: ReportTab
    date_range_label: str
    movements: list[MovementOut] = []
    differences: list[DifferenceItem] = []


class DashboardProductStat(BaseModel):
    """Resumen por producto."""

    id: int
    code: str
    name: str
    category: str
    unit_abbr: str
    quantity: float
    min_quantity: float
    max_quantity: float | None = None
    status: StockStatus
    total_in: int
    total_out: int
    last_movement: datetime | None = None


class DashboardResponse(BaseModel):
    """Métricas generales del inventario."""

    total_products: int
    total_value: float | None = None
    total_ingresos: int
    total_salidas: int
    product_stats: list[DashboardProductStat]
