from datetime import date, datetime, time, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.inventory import (
    Almacen,
    Categoria,
    DetalleFactura,
    DetalleOrdenCompra,
    DetalleOrdenVenta,
    Kardex,
    Producto,
    Stock,
    TipoMovimiento,
    UnidadMedida,
)
from app.schemas.movement import MovementCreate, MovementOut, MovementUpdate
from app.schemas.product import (
    CatalogOptionOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    StockStatus,
)
from app.schemas.report import (
    DashboardProductStat,
    DashboardResponse,
    DifferenceItem,
)
from app.utils import ensure_utc, format_number

_TIPO_CODE_BY_UI = {"Ingreso": "ENTRADA", "Salida": "SALIDA"}
_UI_LABEL_BY_TIPO = {
    "ENTRADA": "Ingreso",
    "SALIDA": "Salida",
    "AJUSTE": "Ajuste",
    "TRASLADO": "Traslado",
}


class EntityNotFoundError(Exception):
    """Error lanzado cuando un registro solicitado no existe."""


class ValidationBusinessError(Exception):
    """Error de validación de reglas de negocio del inventario."""


class ProductHasMovementsError(Exception):
    """Error lanzado al intentar eliminar un producto con movimientos sin confirmación."""


def is_area_unit(unit: UnidadMedida | None) -> bool:
    """Indica si una unidad de medida representa área (m²) y habilita alto × ancho."""
    if unit is None:
        return False
    code = (unit.codigo or "").strip().upper()
    abbr = (unit.abreviatura or "").strip().lower()
    name = (unit.nombre or "").strip().lower()
    return (
        code in {"M2", "MT2", "MTS2", "M²"}
        or "m2" in abbr
        or "m²" in abbr
        or "cuadrado" in name
    )


def get_stock_status(
    quantity: float,
    min_quantity: float,
    max_quantity: float | None,
) -> StockStatus:
    """Determina el nivel de stock (Bajo, Medio, Alto) según los umbrales del producto."""
    if quantity <= min_quantity:
        return "Bajo"
    if max_quantity is not None and max_quantity > 0 and quantity >= max_quantity:
        return "Alto"
    return "Medio"


def _compute_stock_percent(quantity: float, max_quantity: float | None) -> float:
    """Calcula el porcentaje visual de stock acotado entre 0 y 100."""
    if max_quantity is None or max_quantity <= 0:
        return 100.0 if quantity > 0 else 0.0
    return min(100.0, max(0.0, (quantity / max_quantity) * 100.0))


def list_categorias(db: Session) -> list[CatalogOptionOut]:
    """Lista categorías activas ordenadas alfabéticamente."""
    rows = db.scalars(
        select(Categoria).where(Categoria.activo.is_(True)).order_by(Categoria.nombre.asc())
    ).all()
    return [CatalogOptionOut(id=c.id, codigo=c.codigo, nombre=c.nombre) for c in rows]


def list_unidades_medida(db: Session) -> list[CatalogOptionOut]:
    """Lista unidades de medida activas indicando cuáles trabajan por área (m²)."""
    rows = db.scalars(
        select(UnidadMedida)
        .where(UnidadMedida.activo.is_(True))
        .order_by(UnidadMedida.nombre.asc())
    ).all()
    return [
        CatalogOptionOut(
            id=u.id,
            codigo=u.codigo,
            nombre=u.nombre,
            extra=u.abreviatura,
            es_medida=is_area_unit(u),
        )
        for u in rows
    ]


def list_almacenes(db: Session) -> list[CatalogOptionOut]:
    """Lista almacenes activos priorizando el almacén principal."""
    rows = db.scalars(
        select(Almacen)
        .where(Almacen.activo.is_(True))
        .order_by(Almacen.es_principal.desc(), Almacen.nombre.asc())
    ).all()
    return [
        CatalogOptionOut(
            id=a.id,
            codigo=a.codigo,
            nombre=a.nombre,
            extra="principal" if a.es_principal else None,
        )
        for a in rows
    ]


def compute_stock_map(db: Session) -> dict[int, float]:
    """Suma las existencias disponibles en stock por producto entre todos los almacenes."""
    rows = db.scalars(select(Stock)).all()
    stock_map: dict[int, float] = {}
    for item in rows:
        stock_map[item.producto_id] = stock_map.get(item.producto_id, 0.0) + float(
            item.cantidad_disponible or 0
        )
    return stock_map


def _to_product_out(product: Producto, total_stock: float) -> ProductOut:
    """Convierte un Producto ORM a su esquema de salida enriquecido."""
    min_qty = float(product.stock_minimo or 0)
    max_qty = float(product.stock_maximo) if product.stock_maximo is not None else None
    cat_name = product.categoria.nombre if product.categoria else "-"
    unit_name = product.unidad_medida.nombre if product.unidad_medida else "Unidad"
    unit_abbr = product.unidad_medida.abreviatura if product.unidad_medida else "u"
    return ProductOut(
        id=product.id,
        sku=product.sku,
        nombre=product.nombre,
        descripcion=product.descripcion,
        categoria_id=product.categoria_id,
        categoria_nombre=cat_name,
        unidad_medida_id=product.unidad_medida_id,
        unidad_medida_nombre=unit_name,
        unidad_abreviatura=unit_abbr,
        es_medida=is_area_unit(product.unidad_medida),
        alto=float(product.alto) if product.alto is not None else None,
        ancho=float(product.ancho) if product.ancho is not None else None,
        area=float(product.area) if product.area is not None else None,
        costo_unitario=float(product.costo_unitario or 0),
        precio_venta=float(product.precio_venta or 0),
        impuesto_porcentaje=float(product.impuesto_porcentaje or 0),
        stock_minimo=min_qty,
        stock_maximo=max_qty,
        stock_actual=total_stock,
        status=get_stock_status(total_stock, min_qty, max_qty),
        stock_percent=_compute_stock_percent(total_stock, max_qty),
        activo=bool(product.activo),
        created_at=ensure_utc(product.creado_en),
    )


def _to_movement_out(kardex: Kardex) -> MovementOut:
    """Convierte una fila de Kardex a MovementOut."""
    tipo_code = kardex.tipo_movimiento.codigo if kardex.tipo_movimiento else "ENTRADA"
    ui_type = _UI_LABEL_BY_TIPO.get(tipo_code, tipo_code.title())
    unit = kardex.producto.unidad_medida if kardex.producto else None
    unit_abbr = unit.abreviatura if unit else "u"
    return MovementOut(
        id=kardex.id,
        date=ensure_utc(kardex.fecha_movimiento),
        type=ui_type,
        product_id=kardex.producto_id,
        product_sku=kardex.producto.sku if kardex.producto else "-",
        product_name=kardex.producto.nombre if kardex.producto else "-",
        unit_abbr=unit_abbr,
        es_medida=is_area_unit(unit),
        alto=float(kardex.alto) if kardex.alto is not None else None,
        ancho=float(kardex.ancho) if kardex.ancho is not None else None,
        area=float(kardex.area) if kardex.area is not None else None,
        almacen_id=kardex.almacen_id,
        warehouse=kardex.almacen.nombre if kardex.almacen else "-",
        usuario_id=kardex.usuario_id,
        usuario_nombre=kardex.usuario.name if kardex.usuario else "-",
        quantity=float(kardex.cantidad or 0),
        cost=float(kardex.costo_unitario or 0),
        total_cost=float(kardex.costo_total or 0),
        stock_before=float(kardex.stock_anterior or 0),
        stock_after=float(kardex.stock_posterior or 0),
        referencia_tipo=kardex.referencia_tipo,
        referencia_id=kardex.referencia_id,
        notes=kardex.observaciones,
        created_at=ensure_utc(kardex.creado_en),
    )


def _resolve_categoria_id(db: Session, categoria_id: int | None) -> int:
    """Valida o resuelve la categoría por defecto."""
    if categoria_id is not None:
        cat = db.get(Categoria, categoria_id)
        if cat is None or not cat.activo:
            raise ValidationBusinessError("La categoría seleccionada no existe.")
        return cat.id
    default_cat = db.scalar(
        select(Categoria).where(Categoria.activo.is_(True)).order_by(Categoria.id.asc())
    )
    if default_cat is None:
        raise ValidationBusinessError("No hay categorías activas registradas.")
    return default_cat.id


def _resolve_unidad(db: Session, unidad_medida_id: int | None) -> UnidadMedida:
    """Valida o resuelve la unidad de medida por defecto."""
    if unidad_medida_id is not None:
        unit = db.get(UnidadMedida, unidad_medida_id)
        if unit is None or not unit.activo:
            raise ValidationBusinessError("La unidad de medida seleccionada no existe.")
        return unit
    default_unit = db.scalar(
        select(UnidadMedida).where(UnidadMedida.activo.is_(True)).order_by(UnidadMedida.id.asc())
    )
    if default_unit is None:
        raise ValidationBusinessError("No hay unidades de medida activas registradas.")
    return default_unit


def _resolve_almacen(
    db: Session,
    almacen_id: int | None,
    warehouse: str | None,
) -> Almacen:
    """Resuelve el almacén por ID, nombre o almacén principal por defecto."""
    if almacen_id is not None:
        alm = db.get(Almacen, almacen_id)
        if alm is None or not alm.activo:
            raise EntityNotFoundError("Almacén no encontrado.")
        return alm

    if warehouse and warehouse.strip():
        needle = warehouse.strip().lower()
        alm = db.scalar(
            select(Almacen).where(
                Almacen.activo.is_(True),
                func.lower(Almacen.nombre) == needle,
            )
        )
        if alm is None:
            raise EntityNotFoundError(f"Almacén '{warehouse}' no encontrado.")
        return alm

    principal = db.scalar(
        select(Almacen)
        .where(Almacen.activo.is_(True))
        .order_by(Almacen.es_principal.desc(), Almacen.id.asc())
    )
    if principal is None:
        raise ValidationBusinessError("No hay almacenes activos configurados.")
    return principal


def _compute_product_dimensions(
    unit: UnidadMedida,
    alto: float | None,
    ancho: float | None,
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Calcula dimensiones y área base solo cuando el producto usa unidad de área (m²)."""
    if not is_area_unit(unit):
        return None, None, None
    if alto is not None and ancho is not None and alto > 0 and ancho > 0:
        area = round(alto * ancho, 4)
        return (
            Decimal(str(round(alto, 3))),
            Decimal(str(round(ancho, 3))),
            Decimal(str(area)),
        )
    return None, None, None


def list_products(db: Session) -> list[ProductOut]:
    """Lista todos los productos activos ordenados por creación descendente."""
    products = db.scalars(
        select(Producto).where(Producto.activo.is_(True)).order_by(Producto.creado_en.desc())
    ).all()
    stock_map = compute_stock_map(db)
    return [_to_product_out(p, stock_map.get(p.id, 0.0)) for p in products]


def get_product(db: Session, product_id: int) -> ProductOut:
    """Obtiene un producto por su ID con stock consolidado."""
    product = db.get(Producto, product_id)
    if product is None or not product.activo:
        raise EntityNotFoundError("Producto no encontrado.")
    stock_map = compute_stock_map(db)
    return _to_product_out(product, stock_map.get(product.id, 0.0))


def create_product(db: Session, data: ProductCreate) -> ProductOut:
    """Crea un producto nuevo en la tabla productos iniciando con stock 0."""
    sku_clean = data.sku.strip()
    if db.scalar(select(Producto).where(func.lower(Producto.sku) == sku_clean.lower())) is not None:
        raise ValidationBusinessError(f"Ya existe un producto con el SKU '{sku_clean}'.")

    if data.stock_maximo is not None and data.stock_maximo < data.stock_minimo:
        raise ValidationBusinessError(
            "El stock máximo debe ser mayor o igual al stock mínimo."
        )

    categoria_id = _resolve_categoria_id(db, data.categoria_id)
    unit = _resolve_unidad(db, data.unidad_medida_id)
    alto_dec, ancho_dec, area_dec = _compute_product_dimensions(unit, data.alto, data.ancho)

    product = Producto(
        sku=sku_clean,
        nombre=data.nombre.strip(),
        descripcion=data.descripcion.strip() if data.descripcion else None,
        categoria_id=categoria_id,
        unidad_medida_id=unit.id,
        costo_unitario=Decimal(str(round(data.costo_unitario, 4))),
        precio_venta=Decimal(str(round(data.precio_venta, 2))),
        impuesto_porcentaje=Decimal(str(round(data.impuesto_porcentaje, 2))),
        stock_minimo=Decimal(str(round(data.stock_minimo, 3))),
        stock_maximo=(
            Decimal(str(round(data.stock_maximo, 3))) if data.stock_maximo is not None else None
        ),
        alto=alto_dec,
        ancho=ancho_dec,
        area=area_dec,
        activo=True,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return _to_product_out(product, 0.0)


def update_product(db: Session, product_id: int, data: ProductUpdate) -> ProductOut:
    """Actualiza los datos base, unidad, medidas y reglas de stock de un producto."""
    product = db.get(Producto, product_id)
    if product is None or not product.activo:
        raise EntityNotFoundError("Producto no encontrado.")

    if data.sku is not None:
        sku_clean = data.sku.strip()
        dup = db.scalar(
            select(Producto).where(
                func.lower(Producto.sku) == sku_clean.lower(),
                Producto.id != product_id,
            )
        )
        if dup is not None:
            raise ValidationBusinessError(f"Ya existe otro producto con el SKU '{sku_clean}'.")
        product.sku = sku_clean

    if data.nombre is not None:
        product.nombre = data.nombre.strip()
    if "descripcion" in data.model_fields_set:
        product.descripcion = data.descripcion.strip() if data.descripcion else None
    if data.categoria_id is not None:
        product.categoria_id = _resolve_categoria_id(db, data.categoria_id)

    unit = product.unidad_medida
    if data.unidad_medida_id is not None:
        unit = _resolve_unidad(db, data.unidad_medida_id)
        product.unidad_medida_id = unit.id

    alto_val = data.alto if "alto" in data.model_fields_set else (
        float(product.alto) if product.alto is not None else None
    )
    ancho_val = data.ancho if "ancho" in data.model_fields_set else (
        float(product.ancho) if product.ancho is not None else None
    )
    alto_dec, ancho_dec, area_dec = _compute_product_dimensions(unit, alto_val, ancho_val)
    product.alto = alto_dec
    product.ancho = ancho_dec
    product.area = area_dec

    if data.costo_unitario is not None:
        product.costo_unitario = Decimal(str(round(data.costo_unitario, 4)))
    if data.precio_venta is not None:
        product.precio_venta = Decimal(str(round(data.precio_venta, 2)))
    if data.impuesto_porcentaje is not None:
        product.impuesto_porcentaje = Decimal(str(round(data.impuesto_porcentaje, 2)))
    if data.stock_minimo is not None:
        product.stock_minimo = Decimal(str(round(data.stock_minimo, 3)))
    if "stock_maximo" in data.model_fields_set:
        product.stock_maximo = (
            Decimal(str(round(data.stock_maximo, 3))) if data.stock_maximo is not None else None
        )
    if data.activo is not None:
        product.activo = data.activo

    if product.stock_maximo is not None and product.stock_maximo < product.stock_minimo:
        raise ValidationBusinessError(
            "El stock máximo debe ser mayor o igual al stock mínimo."
        )

    db.add(product)
    db.commit()
    db.refresh(product)
    stock_map = compute_stock_map(db)
    return _to_product_out(product, stock_map.get(product.id, 0.0))


def delete_product(db: Session, product_id: int, force: bool = False) -> None:
    """Elimina un producto; si tiene Kardex exige force=True y protege órdenes/facturas."""
    product = db.get(Producto, product_id)
    if product is None:
        raise EntityNotFoundError("Producto no encontrado.")

    doc_refs = (
        (
            db.scalar(
                select(func.count(DetalleOrdenCompra.id)).where(
                    DetalleOrdenCompra.producto_id == product_id
                )
            )
            or 0
        )
        + (
            db.scalar(
                select(func.count(DetalleOrdenVenta.id)).where(
                    DetalleOrdenVenta.producto_id == product_id
                )
            )
            or 0
        )
        + (
            db.scalar(
                select(func.count(DetalleFactura.id)).where(
                    DetalleFactura.producto_id == product_id
                )
            )
            or 0
        )
    )
    if doc_refs > 0:
        raise ValidationBusinessError(
            "No se puede eliminar un producto vinculado a órdenes de compra, venta o facturas."
        )

    kardex_count = (
        db.scalar(select(func.count(Kardex.id)).where(Kardex.producto_id == product_id)) or 0
    )
    if kardex_count > 0 and not force:
        raise ProductHasMovementsError(
            "Este producto tiene historial de movimientos en Kardex. "
            "Confirma force=true para eliminarlo junto con sus registros."
        )

    db.execute(delete(Kardex).where(Kardex.producto_id == product_id))
    db.execute(delete(Stock).where(Stock.producto_id == product_id))
    db.delete(product)
    db.commit()


def _recalculate_warehouse_product_kardex(
    db: Session,
    almacen_id: int,
    producto_id: int,
) -> Stock:
    """Recalcula stock_anterior/posterior en Kardex y sincroniza la tabla stock."""
    entries = db.scalars(
        select(Kardex)
        .where(Kardex.almacen_id == almacen_id, Kardex.producto_id == producto_id)
        .order_by(Kardex.fecha_movimiento.asc(), Kardex.id.asc())
    ).all()

    product = db.get(Producto, producto_id)
    almacen = db.get(Almacen, almacen_id)
    almacen_name = almacen.nombre if almacen else str(almacen_id)

    running_qty = 0.0
    total_qty_in = 0.0
    total_cost_in = 0.0

    for entry in entries:
        efecto = entry.tipo_movimiento.efecto_stock if entry.tipo_movimiento else 1
        qty = float(entry.cantidad)
        before_qty = round(running_qty, 3)
        after_qty = round(running_qty + (efecto * qty), 3)
        if after_qty < 0:
            raise ValidationBusinessError(
                f"Stock insuficiente en '{almacen_name}' "
                f"(disponible: {format_number(before_qty)}, requerido: {format_number(qty)})."
            )

        entry.stock_anterior = Decimal(str(before_qty))
        entry.stock_posterior = Decimal(str(after_qty))
        db.add(entry)
        running_qty = after_qty

        if efecto > 0:
            total_qty_in += qty
            total_cost_in += float(entry.costo_total or 0)

    stock_row = db.scalar(
        select(Stock).where(Stock.almacen_id == almacen_id, Stock.producto_id == producto_id)
    )
    if total_qty_in > 0:
        avg_cost = total_cost_in / total_qty_in
    elif stock_row is not None and float(stock_row.costo_promedio or 0) > 0:
        avg_cost = float(stock_row.costo_promedio)
    else:
        avg_cost = float(product.costo_unitario or 0) if product else 0.0

    if stock_row is None:
        stock_row = Stock(
            almacen_id=almacen_id,
            producto_id=producto_id,
            cantidad_disponible=Decimal(str(round(running_qty, 3))),
            cantidad_reservada=Decimal("0"),
            costo_promedio=Decimal(str(round(avg_cost, 4))),
        )
    else:
        stock_row.cantidad_disponible = Decimal(str(round(running_qty, 3)))
        stock_row.costo_promedio = Decimal(str(round(avg_cost, 4)))

    db.add(stock_row)
    return stock_row


def _filter_by_date_range(
    rows: list[Kardex],
    start_date: date | None,
    end_date: date | None,
) -> list[Kardex]:
    """Filtra registros de Kardex comparando fechas normalizadas a UTC."""
    if not start_date and not end_date:
        return rows

    start_dt = (
        datetime.combine(start_date, time.min, tzinfo=timezone.utc) if start_date else None
    )
    end_dt = datetime.combine(end_date, time.max, tzinfo=timezone.utc) if end_date else None

    filtered: list[Kardex] = []
    for item in rows:
        dt = ensure_utc(item.fecha_movimiento)
        if start_dt and dt < start_dt:
            continue
        if end_dt and dt > end_dt:
            continue
        filtered.append(item)
    return filtered


def list_movements(
    db: Session,
    search: str | None = None,
    movement_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int | None = None,
) -> list[MovementOut]:
    """Lista registros de Kardex filtrados por texto, tipo y rango de fechas."""
    stmt = (
        select(Kardex)
        .join(Kardex.tipo_movimiento)
        .join(Kardex.producto)
        .join(Kardex.almacen)
        .order_by(Kardex.fecha_movimiento.desc(), Kardex.id.desc())
    )
    if movement_type and movement_type != "Todos":
        tipo_code = _TIPO_CODE_BY_UI.get(movement_type, movement_type.upper())
        stmt = stmt.where(TipoMovimiento.codigo == tipo_code)

    rows = db.scalars(stmt).all()
    rows = _filter_by_date_range(rows, start_date, end_date)

    if search and search.strip():
        needle = search.strip().lower()
        rows = [
            k
            for k in rows
            if needle in k.producto.nombre.lower()
            or needle in k.producto.sku.lower()
            or needle in k.almacen.nombre.lower()
        ]

    if limit is not None and limit > 0:
        rows = rows[:limit]

    return [_to_movement_out(k) for k in rows]


def create_movement(db: Session, data: MovementCreate, user_id: int) -> MovementOut:
    """Registra una entrada o salida en Kardex (por cantidad o medidas m²) y actualiza Stock."""
    product = db.get(Producto, data.product_id)
    if product is None or not product.activo:
        raise EntityNotFoundError("Producto no encontrado.")

    unit_is_area = is_area_unit(product.unidad_medida)
    has_any_measure = (data.alto is not None) or (data.ancho is not None)

    kardex_alto: Decimal | None = None
    kardex_ancho: Decimal | None = None
    kardex_area: Decimal | None = None

    if has_any_measure:
        if not unit_is_area:
            raise ValidationBusinessError(
                "Las medidas (alto y ancho) solo aplican a productos con unidad de área (ej. m²)."
            )
        if data.alto is None or data.ancho is None or data.alto <= 0 or data.ancho <= 0:
            raise ValidationBusinessError(
                "Debes indicar tanto el alto como el ancho mayores a cero."
            )
        computed_area = round(float(data.alto) * float(data.ancho) * float(data.piezas), 4)
        qty = float(data.quantity) if data.quantity is not None else round(computed_area, 3)
        kardex_alto = Decimal(str(round(float(data.alto), 3)))
        kardex_ancho = Decimal(str(round(float(data.ancho), 3)))
        kardex_area = Decimal(str(computed_area))
    else:
        if data.quantity is None or data.quantity <= 0:
            raise ValidationBusinessError("La cantidad debe ser mayor que cero.")
        qty = float(data.quantity)
        if unit_is_area:
            kardex_area = Decimal(str(round(qty, 4)))

    if qty <= 0:
        raise ValidationBusinessError("La cantidad calculada debe ser mayor que cero.")

    almacen = _resolve_almacen(db, data.almacen_id, data.warehouse)
    tipo_code = _TIPO_CODE_BY_UI[data.type]
    tipo = db.scalar(select(TipoMovimiento).where(TipoMovimiento.codigo == tipo_code))
    if tipo is None:
        raise ValidationBusinessError(f"Tipo de movimiento '{tipo_code}' no configurado.")

    existing_stock = db.scalar(
        select(Stock).where(Stock.almacen_id == almacen.id, Stock.producto_id == product.id)
    )
    if data.type == "Ingreso":
        unit_cost = float(data.cost if data.cost is not None else product.costo_unitario or 0.0)
        if data.cost is not None and data.cost > 0:
            product.costo_unitario = Decimal(str(round(unit_cost, 4)))
            db.add(product)
    else:
        fallback_cost = (
            float(existing_stock.costo_promedio)
            if existing_stock is not None and float(existing_stock.costo_promedio or 0) > 0
            else float(product.costo_unitario or 0.0)
        )
        unit_cost = float(data.cost if data.cost is not None else fallback_cost)

    total_cost = round(qty * unit_cost, 4)
    entry = Kardex(
        almacen_id=almacen.id,
        producto_id=product.id,
        tipo_movimiento_id=tipo.id,
        usuario_id=user_id,
        cantidad=Decimal(str(round(qty, 3))),
        alto=kardex_alto,
        ancho=kardex_ancho,
        area=kardex_area,
        costo_unitario=Decimal(str(round(unit_cost, 4))),
        costo_total=Decimal(str(total_cost)),
        stock_anterior=Decimal("0"),
        stock_posterior=Decimal("0"),
        referencia_tipo="MANUAL",
        observaciones=data.notes.strip() if data.notes else None,
    )
    db.add(entry)
    db.flush()

    try:
        _recalculate_warehouse_product_kardex(db, almacen.id, product.id)
    except ValidationBusinessError:
        db.rollback()
        raise

    db.commit()
    db.refresh(entry)
    return _to_movement_out(entry)


def update_movement(db: Session, movement_id: int, data: MovementUpdate) -> MovementOut:
    """Actualiza un registro de Kardex y recalcula stock en los almacenes afectados."""
    entry = db.get(Kardex, movement_id)
    if entry is None:
        raise EntityNotFoundError("Movimiento no encontrado.")

    unit_is_area = is_area_unit(entry.producto.unidad_medida if entry.producto else None)
    old_almacen_id = entry.almacen_id

    if "alto" in data.model_fields_set or "ancho" in data.model_fields_set:
        if (data.alto is not None or data.ancho is not None) and not unit_is_area:
            raise ValidationBusinessError(
                "Las medidas (alto y ancho) solo aplican a productos con unidad de área (ej. m²)."
            )
        if "alto" in data.model_fields_set:
            entry.alto = Decimal(str(round(float(data.alto), 3))) if data.alto else None
        if "ancho" in data.model_fields_set:
            entry.ancho = Decimal(str(round(float(data.ancho), 3))) if data.ancho else None

        if entry.alto is not None and entry.ancho is not None and entry.alto > 0 and entry.ancho > 0:
            piezas = float(data.piezas or 1.0)
            computed_area = round(float(entry.alto) * float(entry.ancho) * piezas, 4)
            entry.area = Decimal(str(computed_area))
            if data.quantity is None:
                entry.cantidad = Decimal(str(round(computed_area, 3)))
        else:
            entry.area = (
                Decimal(str(round(float(entry.cantidad), 4))) if unit_is_area else None
            )

    if data.quantity is not None:
        entry.cantidad = Decimal(str(round(float(data.quantity), 3)))
        if unit_is_area and entry.alto is None and entry.ancho is None:
            entry.area = Decimal(str(round(float(entry.cantidad), 4)))

    if data.almacen_id is not None or data.warehouse is not None:
        target_almacen = _resolve_almacen(db, data.almacen_id, data.warehouse)
        entry.almacen_id = target_almacen.id
    if "notes" in data.model_fields_set:
        entry.observaciones = data.notes.strip() if data.notes else None
    if "cost" in data.model_fields_set and data.cost is not None:
        entry.costo_unitario = Decimal(str(round(float(data.cost), 4)))

    entry.costo_total = Decimal(
        str(round(float(entry.cantidad) * float(entry.costo_unitario), 4))
    )
    db.add(entry)
    db.flush()

    try:
        if old_almacen_id != entry.almacen_id:
            _recalculate_warehouse_product_kardex(db, old_almacen_id, entry.producto_id)
        _recalculate_warehouse_product_kardex(db, entry.almacen_id, entry.producto_id)
    except ValidationBusinessError:
        db.rollback()
        raise

    db.commit()
    db.refresh(entry)
    return _to_movement_out(entry)


def delete_movement(db: Session, movement_id: int) -> None:
    """Elimina un registro de Kardex y recalcula el stock del producto en su almacén."""
    entry = db.get(Kardex, movement_id)
    if entry is None:
        raise EntityNotFoundError("Movimiento no encontrado.")

    almacen_id = entry.almacen_id
    producto_id = entry.producto_id
    db.delete(entry)
    db.flush()

    try:
        _recalculate_warehouse_product_kardex(db, almacen_id, producto_id)
    except ValidationBusinessError:
        db.rollback()
        raise

    db.commit()


def get_dashboard_data(db: Session, include_value: bool) -> DashboardResponse:
    """Construye métricas resumidas para el Home y endpoint de dashboard."""
    products = db.scalars(
        select(Producto).where(Producto.activo.is_(True)).order_by(Producto.creado_en.desc())
    ).all()
    stocks = db.scalars(select(Stock)).all()
    kardex_rows = db.scalars(
        select(Kardex).order_by(Kardex.fecha_movimiento.desc(), Kardex.id.desc())
    ).all()

    stock_map: dict[int, float] = {}
    value_map: dict[int, float] = {}
    for st in stocks:
        qty = float(st.cantidad_disponible or 0)
        avg = float(st.costo_promedio or 0)
        stock_map[st.producto_id] = stock_map.get(st.producto_id, 0.0) + qty
        value_map[st.producto_id] = value_map.get(st.producto_id, 0.0) + (qty * avg)

    in_counts: dict[int, int] = {}
    out_counts: dict[int, int] = {}
    last_mov_map: dict[int, datetime] = {}
    total_ingresos = 0
    total_salidas = 0

    for row in kardex_rows:
        pid = row.producto_id
        if pid not in last_mov_map:
            last_mov_map[pid] = ensure_utc(row.fecha_movimiento)
        efecto = row.tipo_movimiento.efecto_stock if row.tipo_movimiento else 0
        if efecto > 0:
            total_ingresos += 1
            in_counts[pid] = in_counts.get(pid, 0) + 1
        elif efecto < 0:
            total_salidas += 1
            out_counts[pid] = out_counts.get(pid, 0) + 1

    total_value = 0.0
    stats: list[DashboardProductStat] = []
    for prod in products:
        qty = stock_map.get(prod.id, 0.0)
        total_value += value_map.get(prod.id, 0.0)
        min_qty = float(prod.stock_minimo or 0)
        max_qty = float(prod.stock_maximo) if prod.stock_maximo is not None else None
        stats.append(
            DashboardProductStat(
                id=prod.id,
                code=prod.sku,
                name=prod.nombre,
                category=prod.categoria.nombre if prod.categoria else "-",
                unit_abbr=prod.unidad_medida.abreviatura if prod.unidad_medida else "u",
                quantity=qty,
                min_quantity=min_qty,
                max_quantity=max_qty,
                status=get_stock_status(qty, min_qty, max_qty),
                total_in=in_counts.get(prod.id, 0),
                total_out=out_counts.get(prod.id, 0),
                last_movement=last_mov_map.get(prod.id),
            )
        )

    return DashboardResponse(
        total_products=len(products),
        total_value=round(total_value, 2) if include_value else None,
        total_ingresos=total_ingresos,
        total_salidas=total_salidas,
        product_stats=stats,
    )


def get_difference_report(
    db: Session,
    start_date: date | None = None,
    end_date: date | None = None,
    show_all: bool = False,
) -> list[DifferenceItem]:
    """Calcula el balance de entradas, salidas, área (m²), stock actual y valorización."""
    if not show_all and (not start_date or not end_date):
        return []

    raw_rows = db.scalars(
        select(Kardex).order_by(Kardex.fecha_movimiento.desc(), Kardex.id.desc())
    ).all()
    if not show_all:
        raw_rows = _filter_by_date_range(raw_rows, start_date, end_date)

    stock_rows = db.scalars(select(Stock)).all()
    stock_by_prod: dict[int, float] = {}
    value_by_prod: dict[int, float] = {}
    for st in stock_rows:
        qty = float(st.cantidad_disponible or 0)
        avg = float(st.costo_promedio or 0)
        stock_by_prod[st.producto_id] = stock_by_prod.get(st.producto_id, 0.0) + qty
        value_by_prod[st.producto_id] = value_by_prod.get(st.producto_id, 0.0) + (qty * avg)

    buckets: dict[int, dict[str, object]] = {}
    for entry in raw_rows:
        prod = entry.producto
        pid = entry.producto_id
        unit = prod.unidad_medida if prod else None
        unit_is_area = is_area_unit(unit)
        if pid not in buckets:
            buckets[pid] = {
                "product_id": pid,
                "code": prod.sku if prod else "-",
                "product_name": prod.nombre if prod else "-",
                "unit_abbr": unit.abreviatura if unit else "u",
                "fallback_cost": float(prod.costo_unitario or 0) if prod else 0.0,
                "qty_in": 0.0,
                "qty_out": 0.0,
                "area_in": 0.0,
                "area_out": 0.0,
            }

        efecto = entry.tipo_movimiento.efecto_stock if entry.tipo_movimiento else 0
        qty = float(entry.cantidad or 0)
        entry_area = (
            float(entry.area)
            if entry.area is not None
            else (qty if unit_is_area else 0.0)
        )
        if efecto > 0:
            buckets[pid]["qty_in"] = float(buckets[pid]["qty_in"]) + qty
            buckets[pid]["area_in"] = float(buckets[pid]["area_in"]) + entry_area
        elif efecto < 0:
            buckets[pid]["qty_out"] = float(buckets[pid]["qty_out"]) + qty
            buckets[pid]["area_out"] = float(buckets[pid]["area_out"]) + entry_area

    result: list[DifferenceItem] = []
    for pid, item in buckets.items():
        qty_in = float(item["qty_in"])
        qty_out = float(item["qty_out"])
        area_in = round(float(item["area_in"]), 4)
        area_out = round(float(item["area_out"]), 4)
        stock_actual = stock_by_prod.get(pid, 0.0)
        stock_value = value_by_prod.get(pid, 0.0)
        avg_cost = (
            (stock_value / stock_actual)
            if stock_actual > 0
            else float(item["fallback_cost"])
        )
        result.append(
            DifferenceItem(
                product_id=pid,
                code=str(item["code"]),
                product_name=str(item["product_name"]),
                unit_abbr=str(item["unit_abbr"]),
                qty_in=qty_in,
                qty_out=qty_out,
                qty_diff=qty_in - qty_out,
                area_in=area_in,
                area_out=area_out,
                area_diff=round(area_in - area_out, 4),
                stock_actual=stock_actual,
                avg_cost=round(avg_cost, 4),
                stock_value=round(stock_value, 2),
            )
        )
    return result
