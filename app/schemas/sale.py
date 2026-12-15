from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PaymentMethod = Literal["EFECTIVO", "TARJETA", "TRANSFERENCIA", "CREDITO", "OTRO"]
SaleStatus = Literal["BORRADOR", "CONFIRMADA", "DESPACHADA", "FACTURADA", "CANCELADA"]
InvoiceStatus = Literal["EMITIDA", "PAGADA", "PARCIAL", "ANULADA"]
SaleItemType = Literal["PRODUCTO", "SERVICIO"]


class CustomerCreate(BaseModel):
    """Payload para registrar un cliente vinculado a persona natural o jurídica."""

    tipo_persona: Literal["NATURAL", "JURIDICA"] = "NATURAL"
    tipo_documento: str = Field(default="NIT", min_length=1, max_length=20)
    numero_documento: str = Field(..., min_length=1, max_length=30)
    nombres: str | None = Field(default=None, max_length=100)
    apellidos: str | None = Field(default=None, max_length=100)
    razon_social: str | None = Field(default=None, max_length=150)
    email: str | None = Field(default=None, max_length=150)
    telefono: str | None = Field(default=None, max_length=30)
    direccion: str | None = None
    codigo: str | None = Field(default=None, max_length=30)
    limite_credito: float = Field(default=0.0, ge=0)
    dias_credito: int = Field(default=0, ge=0)
    notas: str | None = None


class CustomerOut(BaseModel):
    """Representación pública de un cliente del catálogo de ventas."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre_completo: str
    tipo_persona: str
    tipo_documento: str
    numero_documento: str
    email: str | None = None
    telefono: str | None = None
    direccion: str | None = None
    limite_credito: float
    dias_credito: int
    activo: bool


class PendingExitOut(BaseModel):
    """Salida de Kardex registrada previamente y pendiente de vincular a una venta."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    fecha: datetime
    product_id: int
    product_sku: str
    product_name: str
    unit_abbr: str
    es_medida: bool = False
    alto: float | None = None
    ancho: float | None = None
    area: float | None = None
    almacen_id: int
    almacen_nombre: str
    quantity: float
    suggested_price: float
    tax_pct: float
    notes: str | None = None


class SaleItemCreate(BaseModel):
    """Línea de producto, salida vinculada o servicio adicional en una orden de venta."""

    tipo_item: SaleItemType = "PRODUCTO"
    product_id: int | None = None
    kardex_id: int | None = None
    descripcion: str | None = Field(default=None, max_length=255)
    quantity: float | None = Field(default=None, gt=0)
    alto: float | None = Field(default=None, gt=0)
    ancho: float | None = Field(default=None, gt=0)
    piezas: float = Field(default=1.0, gt=0)
    precio_unitario: float | None = Field(default=None, ge=0)
    descuento: float = Field(default=0.0, ge=0)
    impuesto_porcentaje: float | None = Field(default=None, ge=0, le=100)


class SaleItemOut(BaseModel):
    """Detalle de una línea de producto, salida vinculada o servicio registrada en la venta."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo_item: str = "PRODUCTO"
    producto_id: int | None = None
    kardex_id: int | None = None
    product_sku: str
    product_name: str
    unit_abbr: str
    cantidad: float
    precio_unitario: float
    descuento: float
    impuesto_porcentaje: float
    subtotal: float


class InvoiceCreate(BaseModel):
    """Opciones para emitir una factura a partir de una orden de venta."""

    serie: str = Field(default="A", min_length=1, max_length=15)
    metodo_pago: PaymentMethod = "EFECTIVO"
    fecha_vencimiento: date | None = None
    observaciones: str | None = None
    marcar_pagada: bool = False


class InvoiceItemOut(BaseModel):
    """Línea de detalle de una factura emitida."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo_item: str = "PRODUCTO"
    producto_id: int | None = None
    product_sku: str
    descripcion: str
    cantidad: float
    precio_unitario: float
    descuento: float
    impuesto_porcentaje: float
    impuesto_monto: float
    subtotal: float
    total_linea: float


class InvoiceOut(BaseModel):
    """Encabezado y detalle completo de una factura."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    serie: str
    numero_factura: str
    orden_venta_id: int | None = None
    numero_orden: str | None = None
    cliente_id: int
    cliente_nombre: str
    cliente_documento: str
    cliente_direccion: str | None = None
    usuario_id: int
    usuario_nombre: str
    fecha_emision: datetime
    fecha_vencimiento: date | None = None
    metodo_pago: str
    estado: str
    subtotal: float
    impuestos: float
    descuento: float
    total: float
    observaciones: str | None = None
    detalles: list[InvoiceItemOut] = Field(default_factory=list)


class SaleCreate(BaseModel):
    """Payload para registrar una orden de venta con emisión opcional de factura."""

    cliente_id: int | None = None
    almacen_id: int | None = None
    items: list[SaleItemCreate] = Field(..., min_length=1)
    observaciones: str | None = None
    emitir_factura: bool = False
    serie: str = Field(default="A", min_length=1, max_length=15)
    metodo_pago: PaymentMethod = "EFECTIVO"
    fecha_vencimiento: date | None = None
    marcar_pagada: bool = False


class SaleOut(BaseModel):
    """Orden de venta completa con sus líneas y factura asociada (si fue emitida)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    numero_orden: str
    cliente_id: int
    cliente_nombre: str
    cliente_documento: str
    almacen_id: int
    almacen_nombre: str
    usuario_id: int
    usuario_nombre: str
    fecha_orden: datetime
    estado: str
    subtotal: float
    impuestos: float
    descuento: float
    total: float
    observaciones: str | None = None
    detalles: list[SaleItemOut] = Field(default_factory=list)
    factura: InvoiceOut | None = None
