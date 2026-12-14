from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StockStatus = Literal["Bajo", "Medio", "Alto"]


class CatalogOptionOut(BaseModel):
    """Opción simple para catálogos desplegables (categorías, unidades y almacenes)."""

    id: int
    codigo: str
    nombre: str
    extra: str | None = None
    es_medida: bool = False


class ProductCreate(BaseModel):
    """Payload para crear un producto en el catálogo nuevo."""

    sku: str = Field(..., min_length=1, max_length=50)
    nombre: str = Field(..., min_length=1, max_length=150)
    categoria_id: int | None = None
    unidad_medida_id: int | None = None
    descripcion: str | None = None
    costo_unitario: float = Field(default=0.0, ge=0)
    precio_venta: float = Field(default=0.0, ge=0)
    impuesto_porcentaje: float = Field(default=0.0, ge=0, le=100)
    stock_minimo: float = Field(default=5.0, ge=0)
    stock_maximo: float | None = Field(default=100.0, ge=0)
    alto: float | None = Field(default=None, ge=0)
    ancho: float | None = Field(default=None, ge=0)


class ProductUpdate(BaseModel):
    """Payload parcial para editar un producto."""

    sku: str | None = Field(default=None, min_length=1, max_length=50)
    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    categoria_id: int | None = None
    unidad_medida_id: int | None = None
    descripcion: str | None = None
    costo_unitario: float | None = Field(default=None, ge=0)
    precio_venta: float | None = Field(default=None, ge=0)
    impuesto_porcentaje: float | None = Field(default=None, ge=0, le=100)
    stock_minimo: float | None = Field(default=None, ge=0)
    stock_maximo: float | None = Field(default=None, ge=0)
    alto: float | None = Field(default=None, ge=0)
    ancho: float | None = Field(default=None, ge=0)
    activo: bool | None = None


class ProductOut(BaseModel):
    """Representación pública de un producto con categoría, unidad, medidas y stock."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    sku: str
    nombre: str
    descripcion: str | None = None
    categoria_id: int
    categoria_nombre: str
    unidad_medida_id: int
    unidad_medida_nombre: str
    unidad_abreviatura: str
    es_medida: bool = False
    alto: float | None = None
    ancho: float | None = None
    area: float | None = None
    costo_unitario: float
    precio_venta: float
    impuesto_porcentaje: float
    stock_minimo: float
    stock_maximo: float | None = None
    stock_actual: float
    status: StockStatus
    stock_percent: float
    activo: bool
    created_at: datetime
