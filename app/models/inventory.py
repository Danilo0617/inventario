from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false as sa_false,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

BIGINT_PK = BigInteger().with_variant(Integer, "sqlite")
JSONB_TYPE = JSON().with_variant(JSONB, "postgresql")
INET_TYPE = String(45).with_variant(INET, "postgresql")


def _utc_now_aware() -> datetime:
    """Retorna la fecha y hora actual en UTC con zona horaria."""
    return datetime.now(timezone.utc)


def _utc_now_naive() -> datetime:
    """Retorna la fecha y hora actual UTC sin tzinfo (compatible con TIMESTAMP en PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Role(Base):
    """Roles de acceso del sistema (Admon, Empleado, Lector)."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    permisos: Mapped[dict[str, Any]] = mapped_column(JSONB_TYPE, nullable=False, default=dict)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    usuarios: Mapped[list["Usuario"]] = relationship(back_populates="rol")


class Persona(Base):
    """Personas naturales o jurídicas vinculadas a usuarios, clientes o proveedores."""

    __tablename__ = "personas"
    __table_args__ = (
        UniqueConstraint("tipo_documento", "numero_documento", name="uq_personas_documento"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    tipo_persona: Mapped[str] = mapped_column(String(20), nullable=False, default="NATURAL")
    tipo_documento: Mapped[str] = mapped_column(String(20), nullable=False, default="INTERNO")
    numero_documento: Mapped[str] = mapped_column(String(30), nullable=False)
    nombres: Mapped[str | None] = mapped_column(String(100), nullable=True)
    apellidos: Mapped[str | None] = mapped_column(String(100), nullable=True)
    razon_social: Mapped[str | None] = mapped_column(String(150), nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), nullable=True, unique=True)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    direccion: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    usuario: Mapped["Usuario | None"] = relationship(back_populates="persona", uselist=False)
    cliente: Mapped["Cliente | None"] = relationship(back_populates="persona", uselist=False)
    proveedor: Mapped["Proveedor | None"] = relationship(back_populates="persona", uselist=False)


class Usuario(Base):
    """Usuarios autenticables del sistema vinculados a Persona y Role."""

    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    auth_user_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), nullable=True, unique=True, index=True
    )
    persona_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("personas.id"), nullable=False, unique=True
    )
    rol_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("roles.id"), nullable=False)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa_false()
    )
    ultimo_acceso: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    bloqueado: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    persona: Mapped["Persona"] = relationship(back_populates="usuario", lazy="joined")
    rol: Mapped["Role"] = relationship(back_populates="usuarios", lazy="joined")

    @property
    def name(self) -> str:
        """Nombre completo del usuario derivado de su registro en personas."""
        if self.persona is None:
            return self.username
        parts = [p for p in (self.persona.nombres, self.persona.apellidos) if p]
        if parts:
            return " ".join(parts)
        return self.persona.razon_social or self.username

    @property
    def email(self) -> str:
        """Correo electrónico del usuario en personas (o username como respaldo)."""
        if self.persona and self.persona.email:
            return self.persona.email
        return self.username

    @property
    def role(self) -> str:
        """Nombre del rol asignado al usuario."""
        return self.rol.nombre if self.rol else "Empleado"

    @property
    def created_at(self) -> datetime:
        """Alias compatible para fecha de creación."""
        return self.creado_en


class Auditoria(Base):
    """Bitácora de auditoría sobre acciones en las tablas del sistema."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    usuario_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("usuarios.id"), nullable=True
    )
    tabla_afectada: Mapped[str] = mapped_column(String(100), nullable=False)
    registro_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    accion: Mapped[str] = mapped_column(String(20), nullable=False)
    datos_anteriores: Mapped[dict[str, Any] | None] = mapped_column(JSONB_TYPE, nullable=True)
    datos_nuevos: Mapped[dict[str, Any] | None] = mapped_column(JSONB_TYPE, nullable=True)
    ip_origen: Mapped[str | None] = mapped_column(INET_TYPE, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)


class Categoria(Base):
    """Categorías jerárquicas para clasificar productos."""

    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    categoria_padre_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categorias.id"), nullable=True
    )
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    productos: Mapped[list["Producto"]] = relationship(back_populates="categoria")


class UnidadMedida(Base):
    """Unidades de medida disponibles para los productos."""

    __tablename__ = "unidades_medida"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    abreviatura: Mapped[str] = mapped_column(String(15), nullable=False)
    permite_decimales: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    productos: Mapped[list["Producto"]] = relationship(back_populates="unidad_medida")


class Producto(Base):
    """Catálogo maestro de productos (SKU, costos, precios y umbrales de stock)."""

    __tablename__ = "productos"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    categoria_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("categorias.id"), nullable=False
    )
    unidad_medida_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("unidades_medida.id"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    codigo_barras: Mapped[str | None] = mapped_column(String(60), nullable=True, unique=True)
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    precio_venta: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuesto_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    stock_minimo: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=5)
    stock_maximo: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True, default=100)
    alto: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    ancho: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    area: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    categoria: Mapped["Categoria"] = relationship(back_populates="productos", lazy="joined")
    unidad_medida: Mapped["UnidadMedida"] = relationship(back_populates="productos", lazy="joined")
    stocks: Mapped[list["Stock"]] = relationship(
        back_populates="producto", cascade="all, delete-orphan"
    )
    kardex_items: Mapped[list["Kardex"]] = relationship(back_populates="producto")


class Almacen(Base):
    """Almacenes o bodegas donde se resguarda el stock."""

    __tablename__ = "almacenes"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    responsable_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("usuarios.id"), nullable=True
    )
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    direccion: Mapped[str | None] = mapped_column(Text, nullable=True)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    es_principal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    stocks: Mapped[list["Stock"]] = relationship(back_populates="almacen")
    kardex_items: Mapped[list["Kardex"]] = relationship(back_populates="almacen")


class Stock(Base):
    """Existencias consolidadas por producto y almacén."""

    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint("almacen_id", "producto_id", name="uq_stock_almacen_producto"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    almacen_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("almacenes.id"), nullable=False)
    producto_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("productos.id"), nullable=False)
    cantidad_disponible: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=0
    )
    cantidad_reservada: Mapped[Decimal] = mapped_column(
        Numeric(14, 3), nullable=False, default=0
    )
    costo_promedio: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    ubicacion_fisica: Mapped[str | None] = mapped_column(String(50), nullable=True)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    almacen: Mapped["Almacen"] = relationship(back_populates="stocks", lazy="joined")
    producto: Mapped["Producto"] = relationship(back_populates="stocks")


class TipoMovimiento(Base):
    """Catálogo de tipos de movimiento de Kardex (ENTRADA, SALIDA, AJUSTE, TRASLADO)."""

    __tablename__ = "tipos_movimiento"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    efecto_stock: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    descripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    kardex_items: Mapped[list["Kardex"]] = relationship(back_populates="tipo_movimiento")


class Kardex(Base):
    """Historial transaccional de entradas y salidas por almacén y producto."""

    __tablename__ = "kardex"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    almacen_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("almacenes.id"), nullable=False)
    producto_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("productos.id"), nullable=False)
    tipo_movimiento_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tipos_movimiento.id"), nullable=False
    )
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuarios.id"), nullable=False)
    fecha_movimiento: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive
    )
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    alto: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    ancho: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    area: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=0)
    costo_total: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False, default=0)
    stock_anterior: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    stock_posterior: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    referencia_tipo: Mapped[str | None] = mapped_column(String(50), nullable=True)
    referencia_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)

    almacen: Mapped["Almacen"] = relationship(back_populates="kardex_items", lazy="joined")
    producto: Mapped["Producto"] = relationship(back_populates="kardex_items", lazy="joined")
    tipo_movimiento: Mapped["TipoMovimiento"] = relationship(
        back_populates="kardex_items", lazy="joined"
    )
    usuario: Mapped["Usuario"] = relationship(lazy="joined")


class Cliente(Base):
    """Clientes vinculados a un registro de personas."""

    __tablename__ = "clientes"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    persona_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("personas.id"), nullable=False, unique=True
    )
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    limite_credito: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    dias_credito: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    persona: Mapped["Persona"] = relationship(back_populates="cliente", lazy="joined")
    ordenes_venta: Mapped[list["OrdenVenta"]] = relationship(back_populates="cliente")
    facturas: Mapped[list["EncabezadoFactura"]] = relationship(back_populates="cliente")

    @property
    def nombre_completo(self) -> str:
        """Nombre o razón social del cliente derivado de su registro en personas."""
        if self.persona is None:
            return self.codigo
        if self.persona.tipo_persona == "JURIDICA" and self.persona.razon_social:
            return self.persona.razon_social
        parts = [p for p in (self.persona.nombres, self.persona.apellidos) if p]
        if parts:
            return " ".join(parts)
        return self.persona.razon_social or self.codigo


class Proveedor(Base):
    """Proveedores vinculados a un registro de personas."""

    __tablename__ = "proveedores"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    persona_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("personas.id"), nullable=False, unique=True
    )
    codigo: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre_contacto: Mapped[str | None] = mapped_column(String(120), nullable=True)
    condicion_pago: Mapped[str | None] = mapped_column(String(50), nullable=True)
    dias_entrega_estimados: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    persona: Mapped["Persona"] = relationship(back_populates="proveedor")


class OrdenCompra(Base):
    """Encabezado de órdenes de compra a proveedores."""

    __tablename__ = "ordenes_compra"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    numero_orden: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    proveedor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("proveedores.id"), nullable=False
    )
    almacen_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("almacenes.id"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuarios.id"), nullable=False)
    fecha_orden: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    fecha_entrega_esperada: Mapped[date | None] = mapped_column(Date, nullable=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="BORRADOR")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuestos: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )


class DetalleOrdenCompra(Base):
    """Líneas de detalle para órdenes de compra."""

    __tablename__ = "detalle_ordenes_compra"
    __table_args__ = (
        UniqueConstraint("orden_compra_id", "producto_id", name="uq_detalle_oc_producto"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    orden_compra_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ordenes_compra.id"), nullable=False
    )
    producto_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("productos.id"), nullable=False)
    cantidad_solicitada: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    cantidad_recibida: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, default=0)
    costo_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuesto_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)


class OrdenVenta(Base):
    """Encabezado de órdenes de venta a clientes."""

    __tablename__ = "ordenes_venta"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    numero_orden: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    cliente_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("clientes.id"), nullable=False)
    almacen_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("almacenes.id"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuarios.id"), nullable=False)
    fecha_orden: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="BORRADOR")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuestos: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    cliente: Mapped["Cliente"] = relationship(back_populates="ordenes_venta", lazy="joined")
    almacen: Mapped["Almacen"] = relationship(lazy="joined")
    usuario: Mapped["Usuario"] = relationship(lazy="joined")
    detalles: Mapped[list["DetalleOrdenVenta"]] = relationship(
        back_populates="orden_venta",
        cascade="all, delete-orphan",
        order_by="DetalleOrdenVenta.id",
        lazy="selectin",
    )
    factura: Mapped["EncabezadoFactura | None"] = relationship(
        back_populates="orden_venta",
        uselist=False,
        lazy="joined",
    )


class DetalleOrdenVenta(Base):
    """Líneas de detalle para órdenes de venta."""

    __tablename__ = "detalle_ordenes_venta"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    orden_venta_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ordenes_venta.id"), nullable=False
    )
    producto_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("productos.id"), nullable=True
    )
    kardex_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("kardex.id"), nullable=True
    )
    tipo_item: Mapped[str] = mapped_column(String(20), nullable=False, default="PRODUCTO")
    descripcion: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuesto_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)

    orden_venta: Mapped["OrdenVenta"] = relationship(back_populates="detalles")
    producto: Mapped["Producto | None"] = relationship(lazy="joined")
    kardex: Mapped["Kardex | None"] = relationship(lazy="joined")


class EncabezadoFactura(Base):
    """Encabezado de facturas emitidas."""

    __tablename__ = "encabezado_facturas"
    __table_args__ = (
        UniqueConstraint("serie", "numero_factura", name="uq_encabezado_facturas_serie_num"),
    )

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    serie: Mapped[str] = mapped_column(String(15), nullable=False)
    numero_factura: Mapped[str] = mapped_column(String(30), nullable=False)
    orden_venta_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ordenes_venta.id"), nullable=True, unique=True
    )
    cliente_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("clientes.id"), nullable=False)
    usuario_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuarios.id"), nullable=False)
    fecha_emision: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive
    )
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date, nullable=True)
    metodo_pago: Mapped[str] = mapped_column(String(30), nullable=False, default="EFECTIVO")
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="EMITIDA")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuestos: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utc_now_naive, onupdate=_utc_now_naive
    )

    orden_venta: Mapped["OrdenVenta | None"] = relationship(back_populates="factura")
    cliente: Mapped["Cliente"] = relationship(back_populates="facturas", lazy="joined")
    usuario: Mapped["Usuario"] = relationship(lazy="joined")
    detalles: Mapped[list["DetalleFactura"]] = relationship(
        back_populates="factura",
        cascade="all, delete-orphan",
        order_by="DetalleFactura.id",
        lazy="selectin",
    )


class DetalleFactura(Base):
    """Líneas de detalle de facturas."""

    __tablename__ = "detalle_facturas"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    factura_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("encabezado_facturas.id"), nullable=False
    )
    producto_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("productos.id"), nullable=True
    )
    tipo_item: Mapped[str] = mapped_column(String(20), nullable=False, default="PRODUCTO")
    descripcion: Mapped[str] = mapped_column(String(255), nullable=False)
    cantidad: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    descuento: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    impuesto_porcentaje: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    impuesto_monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_linea: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=_utc_now_naive)

    factura: Mapped["EncabezadoFactura"] = relationship(back_populates="detalles")
    producto: Mapped["Producto | None"] = relationship(lazy="joined")


class PasswordResetToken(Base):
    """Tokens temporales de recuperación de contraseña (almacenados como hash SHA-256)."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("usuarios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now_aware
    )
