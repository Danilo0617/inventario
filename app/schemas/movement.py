from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MovementType = Literal["Ingreso", "Salida", "Ajuste", "Traslado"]


class MovementCreate(BaseModel):
    """Payload para registrar un movimiento de Kardex (por cantidad o medidas m²)."""

    type: Literal["Ingreso", "Salida"]
    product_id: int
    quantity: float | None = Field(default=None, gt=0)
    alto: float | None = Field(default=None, gt=0)
    ancho: float | None = Field(default=None, gt=0)
    piezas: float = Field(default=1.0, gt=0)
    almacen_id: int | None = None
    warehouse: str | None = Field(default=None, min_length=1, max_length=100)
    cost: float | None = Field(default=None, ge=0)
    notes: str | None = None


class MovementUpdate(BaseModel):
    """Payload para actualizar un movimiento existente en Kardex."""

    quantity: float | None = Field(default=None, gt=0)
    alto: float | None = Field(default=None, gt=0)
    ancho: float | None = Field(default=None, gt=0)
    piezas: float | None = Field(default=None, gt=0)
    almacen_id: int | None = None
    warehouse: str | None = Field(default=None, min_length=1, max_length=100)
    cost: float | None = Field(default=None, ge=0)
    notes: str | None = None


class MovementOut(BaseModel):
    """Representación de un registro de Kardex enriquecido con producto, medidas y almacén."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    date: datetime
    type: str
    product_id: int
    product_sku: str
    product_name: str
    unit_abbr: str
    es_medida: bool = False
    alto: float | None = None
    ancho: float | None = None
    area: float | None = None
    almacen_id: int
    warehouse: str
    usuario_id: int
    usuario_nombre: str
    quantity: float
    cost: float
    total_cost: float
    stock_before: float
    stock_after: float
    referencia_tipo: str | None = None
    referencia_id: int | None = None
    notes: str | None = None
    created_at: datetime
