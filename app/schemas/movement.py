from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MovementType = Literal["Ingreso", "Salida", "Edición"]


class MovementCreate(BaseModel):
    """Payload para registrar un movimiento de inventario."""

    type: Literal["Ingreso", "Salida"]
    product_id: str
    quantity: float = Field(default=0.0, ge=0)
    height: float | None = Field(default=None, ge=0)
    width: float | None = Field(default=None, ge=0)
    warehouse: str = Field(default="Principal", min_length=1, max_length=100)
    notes: str | None = None
    cost: float | None = Field(default=None, ge=0)


class MovementUpdate(BaseModel):
    """Payload para actualizar un movimiento existente."""

    quantity: float | None = Field(default=None, ge=0)
    warehouse: str | None = Field(default=None, min_length=1, max_length=100)
    notes: str | None = None
    height: float | None = Field(default=None, ge=0)
    width: float | None = Field(default=None, ge=0)
    cost: float | None = Field(default=None, ge=0)


class MovementOut(BaseModel):
    """Representación de un movimiento de inventario."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    date: datetime
    type: str
    product_id: str
    product_name: str
    quantity: float
    height: float | None = None
    width: float | None = None
    warehouse: str
    notes: str | None = None
    cost: float | None = None
    created_at: datetime
