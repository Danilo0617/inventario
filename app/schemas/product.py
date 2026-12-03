from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProductType = Literal["Plancha", "Unidad"]
StockStatus = Literal["Bajo", "Medio", "Alto"]


class ProductBase(BaseModel):
    """Campos compartidos de un producto."""

    code: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    type: ProductType
    min_quantity: int = Field(default=5, ge=0)
    max_quantity: int = Field(default=100, ge=0)
    height: float | None = Field(default=None, ge=0)
    width: float | None = Field(default=None, ge=0)


class ProductCreate(ProductBase):
    """Payload para crear un producto en el catálogo."""

    cost: float = Field(default=0.0, ge=0)


class ProductUpdate(BaseModel):
    """Payload parcial para editar un producto."""

    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    type: ProductType | None = None
    min_quantity: int | None = Field(default=None, ge=0)
    max_quantity: int | None = Field(default=None, ge=0)
    height: float | None = Field(default=None, ge=0)
    width: float | None = Field(default=None, ge=0)


class ProductOut(BaseModel):
    """Representación pública de un producto con stock y estado calculado."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    type: str
    quantity: float
    min_quantity: int
    max_quantity: int
    height: float | None = None
    width: float | None = None
    area: float | None = None
    cost: float
    status: StockStatus
    stock_percent: float
    created_at: datetime
