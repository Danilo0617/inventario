from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.movement import MovementOut
from app.schemas.product import StockStatus

ReportTab = Literal["Ingreso", "Salida", "Diferencia"]


class DifferenceItem(BaseModel):
    """Balance de entradas y salidas por producto y área en m²."""

    product_id: str
    code: str
    product_name: str
    qty_in: float
    qty_out: float
    qty_diff: float
    area_in: float
    area_out: float
    area_diff: float


class ReportResponse(BaseModel):
    """Respuesta estructurada de reportes para la API."""

    tab: ReportTab
    date_range_label: str
    movements: list[MovementOut] = []
    differences: list[DifferenceItem] = []


class DashboardProductStat(BaseModel):
    """Resumen por producto mostrado en la tabla del dashboard."""

    id: str
    code: str
    name: str
    type: str
    quantity: float
    min_quantity: int
    max_quantity: int
    status: StockStatus
    total_in: int
    total_out: int
    last_movement: datetime | None = None


class DashboardResponse(BaseModel):
    """Métricas generales y estado detallado del inventario."""

    total_products: int
    total_value: float | None = None
    total_ingresos: int
    total_salidas: int
    product_stats: list[DashboardProductStat]
