from datetime import date, datetime, time, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory import Movement, Product
from app.schemas.movement import MovementCreate, MovementOut, MovementUpdate
from app.schemas.product import ProductCreate, ProductOut, ProductUpdate, StockStatus
from app.schemas.report import (
    DashboardProductStat,
    DashboardResponse,
    DifferenceItem,
)
from app.utils import ensure_utc


class EntityNotFoundError(Exception):
    """Error lanzado cuando un registro solicitado no existe."""


class ValidationBusinessError(Exception):
    """Error de validación de reglas de negocio del inventario."""


class ProductHasMovementsError(Exception):
    """Error lanzado al intentar eliminar un producto con movimientos sin confirmación."""


def get_stock_status(quantity: float, min_quantity: int, max_quantity: int) -> StockStatus:
    """Determina el nivel de stock (Bajo, Medio, Alto) según los umbrales del producto."""
    if quantity <= min_quantity:
        return "Bajo"
    if quantity >= max_quantity:
        return "Alto"
    return "Medio"


def _compute_stock_percent(quantity: float, max_quantity: int) -> float:
    """Calcula el porcentaje visual de stock acotado entre 0 y 100."""
    if max_quantity <= 0:
        return 100.0 if quantity > 0 else 0.0
    return min(100.0, max(0.0, (quantity / max_quantity) * 100.0))


def compute_stock_map(db: Session) -> dict[str, float]:
    """Calcula el stock real por producto sumando Ingresos menos Salidas."""
    movements = db.scalars(select(Movement)).all()
    stock_map: dict[str, float] = {}
    for mov in movements:
        current = stock_map.get(mov.product_id, 0.0)
        if mov.type == "Ingreso":
            stock_map[mov.product_id] = current + float(mov.quantity)
        elif mov.type == "Salida":
            stock_map[mov.product_id] = current - float(mov.quantity)
    return stock_map


def sync_product_stock(db: Session, product_id: str) -> float:
    """Recalcula y persiste en la tabla products el stock real de un producto."""
    product = db.get(Product, product_id)
    if product is None:
        return 0.0
    movements = db.scalars(
        select(Movement).where(Movement.product_id == product_id)
    ).all()
    total = 0.0
    for mov in movements:
        if mov.type == "Ingreso":
            total += float(mov.quantity)
        elif mov.type == "Salida":
            total -= float(mov.quantity)
    product.quantity = total
    db.add(product)
    return total


def _to_product_out(product: Product, computed_qty: float) -> ProductOut:
    """Convierte un modelo Product en su esquema de salida enriquecido."""
    min_qty = product.min_quantity if product.min_quantity is not None else 5
    max_qty = product.max_quantity if product.max_quantity is not None else 100
    return ProductOut(
        id=product.id,
        code=product.code,
        name=product.name,
        type=product.type,
        quantity=computed_qty,
        min_quantity=min_qty,
        max_quantity=max_qty,
        height=product.height,
        width=product.width,
        area=product.area,
        cost=float(product.cost or 0.0),
        status=get_stock_status(computed_qty, min_qty, max_qty),
        stock_percent=_compute_stock_percent(computed_qty, max_qty),
        created_at=ensure_utc(product.created_at),
    )


def _to_movement_out(mov: Movement) -> MovementOut:
    """Convierte un modelo Movement en su esquema de salida con fechas UTC."""
    return MovementOut(
        id=mov.id,
        date=ensure_utc(mov.date),
        type=mov.type,
        product_id=mov.product_id,
        product_name=mov.product_name,
        quantity=float(mov.quantity or 0.0),
        height=mov.height,
        width=mov.width,
        warehouse=mov.warehouse,
        notes=mov.notes,
        cost=mov.cost,
        created_at=ensure_utc(mov.created_at),
    )


def list_products(db: Session) -> list[ProductOut]:
    """Lista todos los productos ordenados por creación descendente con stock calculado."""
    products = db.scalars(select(Product).order_by(Product.created_at.desc())).all()
    stock_map = compute_stock_map(db)
    return [_to_product_out(p, stock_map.get(p.id, 0.0)) for p in products]


def get_product(db: Session, product_id: str) -> ProductOut:
    """Obtiene un producto por su ID con stock calculado."""
    product = db.get(Product, product_id)
    if product is None:
        raise EntityNotFoundError("Producto no encontrado.")
    stock_map = compute_stock_map(db)
    return _to_product_out(product, stock_map.get(product.id, 0.0))


def _calculate_product_area(
    product_type: str,
    height: float | None,
    width: float | None,
) -> float | None:
    """Calcula el área para planchas cuando ambas dimensiones son mayores que cero."""
    if product_type == "Plancha" and height and width and height > 0 and width > 0:
        return round(height * width, 4)
    return None


def create_product(db: Session, data: ProductCreate) -> ProductOut:
    """Crea un producto nuevo en el catálogo iniciando siempre con stock 0."""
    height = data.height if data.type == "Plancha" and data.height and data.height > 0 else None
    width = data.width if data.type == "Plancha" and data.width and data.width > 0 else None
    area = _calculate_product_area(data.type, height, width)

    product = Product(
        code=data.code.strip(),
        name=data.name.strip(),
        type=data.type,
        quantity=0.0,
        min_quantity=data.min_quantity,
        max_quantity=data.max_quantity,
        height=height,
        width=width,
        area=area,
        cost=data.cost,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return _to_product_out(product, 0.0)


def update_product(db: Session, product_id: str, data: ProductUpdate) -> ProductOut:
    """Actualiza los datos base y reglas de un producto existente."""
    product = db.get(Product, product_id)
    if product is None:
        raise EntityNotFoundError("Producto no encontrado.")

    if data.code is not None:
        product.code = data.code.strip()
    if data.name is not None:
        product.name = data.name.strip()
    if data.type is not None:
        product.type = data.type
    if data.min_quantity is not None:
        product.min_quantity = data.min_quantity
    if data.max_quantity is not None:
        product.max_quantity = data.max_quantity

    if product.type == "Unidad":
        product.height = None
        product.width = None
        product.area = None
    else:
        if "height" in data.model_fields_set:
            product.height = data.height if data.height and data.height > 0 else None
        if "width" in data.model_fields_set:
            product.width = data.width if data.width and data.width > 0 else None
        product.area = _calculate_product_area(product.type, product.height, product.width)

    db.add(product)
    db.commit()
    db.refresh(product)
    stock_map = compute_stock_map(db)
    return _to_product_out(product, stock_map.get(product.id, 0.0))


def delete_product(db: Session, product_id: str, force: bool = False) -> None:
    """Elimina un producto; si tiene movimientos exige force=True."""
    product = db.get(Product, product_id)
    if product is None:
        raise EntityNotFoundError("Producto no encontrado.")

    movement_count = db.scalar(
        select(func.count(Movement.id)).where(Movement.product_id == product_id)
    ) or 0
    if movement_count > 0 and not force:
        raise ProductHasMovementsError(
            "Este producto tiene historial de movimientos. Confirma force=true para eliminarlo junto con sus registros."
        )

    db.delete(product)
    db.commit()


def _filter_by_date_range(
    movements: list[Movement],
    start_date: date | None,
    end_date: date | None,
) -> list[Movement]:
    """Filtra movimientos de forma segura comparando fechas en UTC."""
    if not start_date and not end_date:
        return movements

    start_dt = (
        datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        if start_date
        else None
    )
    end_dt = (
        datetime.combine(end_date, time.max, tzinfo=timezone.utc)
        if end_date
        else None
    )

    filtered: list[Movement] = []
    for mov in movements:
        mov_dt = ensure_utc(mov.date)
        if start_dt and mov_dt < start_dt:
            continue
        if end_dt and mov_dt > end_dt:
            continue
        filtered.append(mov)
    return filtered


def list_movements(
    db: Session,
    search: str | None = None,
    movement_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int | None = None,
) -> list[MovementOut]:
    """Lista movimientos filtrados por texto, tipo y rango de fechas."""
    stmt = select(Movement).order_by(Movement.date.desc(), Movement.created_at.desc())
    if movement_type and movement_type != "Todos":
        stmt = stmt.where(Movement.type == movement_type)

    movements = db.scalars(stmt).all()
    movements = _filter_by_date_range(movements, start_date, end_date)

    if search and search.strip():
        needle = search.strip().lower()
        movements = [
            m
            for m in movements
            if needle in m.product_name.lower() or needle in m.warehouse.lower()
        ]

    if limit is not None and limit > 0:
        movements = movements[:limit]

    return [_to_movement_out(m) for m in movements]


def create_movement(db: Session, data: MovementCreate) -> MovementOut:
    """Registra un ingreso o salida y recalcula el stock del producto."""
    product = db.get(Product, data.product_id)
    if product is None:
        raise EntityNotFoundError("Producto no encontrado.")

    has_measures = (
        data.height is not None
        and data.width is not None
        and data.height > 0
        and data.width > 0
    )
    if has_measures and product.type != "Plancha":
        raise ValidationBusinessError("El registro por medidas solo está disponible para Planchas.")
    if data.quantity <= 0 and not has_measures:
        raise ValidationBusinessError(
            "Debe ingresar una cantidad mayor a 0 o especificar alto y ancho."
        )

    movement_cost = float(data.cost or 0.0) if data.type == "Ingreso" else 0.0
    movement = Movement(
        type=data.type,
        product_id=product.id,
        product_name=product.name,
        quantity=float(data.quantity or 0.0),
        height=data.height if has_measures else None,
        width=data.width if has_measures else None,
        warehouse=data.warehouse.strip(),
        notes=data.notes.strip() if data.notes else None,
        cost=movement_cost,
    )
    db.add(movement)

    if data.type == "Ingreso" and data.cost is not None and data.cost > 0:
        product.cost = float(data.cost)
        db.add(product)

    db.flush()
    sync_product_stock(db, product.id)
    db.commit()
    db.refresh(movement)
    return _to_movement_out(movement)


def update_movement(db: Session, movement_id: str, data: MovementUpdate) -> MovementOut:
    """Edita un movimiento existente y recalcula el stock asociado."""
    movement = db.get(Movement, movement_id)
    if movement is None:
        raise EntityNotFoundError("Movimiento no encontrado.")

    if data.quantity is not None:
        movement.quantity = float(data.quantity)
    if data.warehouse is not None:
        movement.warehouse = data.warehouse.strip()
    if "notes" in data.model_fields_set:
        movement.notes = data.notes.strip() if data.notes else None
    if "height" in data.model_fields_set:
        movement.height = data.height
    if "width" in data.model_fields_set:
        movement.width = data.width
    if "cost" in data.model_fields_set and data.cost is not None:
        movement.cost = float(data.cost)

    db.add(movement)
    db.flush()
    sync_product_stock(db, movement.product_id)
    db.commit()
    db.refresh(movement)
    return _to_movement_out(movement)


def delete_movement(db: Session, movement_id: str) -> None:
    """Elimina un movimiento y recalcula el stock del producto."""
    movement = db.get(Movement, movement_id)
    if movement is None:
        raise EntityNotFoundError("Movimiento no encontrado.")

    product_id = movement.product_id
    db.delete(movement)
    db.flush()
    sync_product_stock(db, product_id)
    db.commit()


def get_dashboard_data(db: Session, include_value: bool) -> DashboardResponse:
    """Construye métricas y estadísticas detalladas para el Dashboard."""
    products = db.scalars(select(Product).order_by(Product.created_at.desc())).all()
    movements = db.scalars(
        select(Movement).order_by(Movement.date.desc(), Movement.created_at.desc())
    ).all()

    stock_map: dict[str, float] = {}
    in_counts: dict[str, int] = {}
    out_counts: dict[str, int] = {}
    last_mov_map: dict[str, datetime] = {}

    total_ingresos = 0
    total_salidas = 0

    for mov in movements:
        pid = mov.product_id
        if pid not in last_mov_map:
            last_mov_map[pid] = ensure_utc(mov.date)
        if mov.type == "Ingreso":
            total_ingresos += 1
            in_counts[pid] = in_counts.get(pid, 0) + 1
            stock_map[pid] = stock_map.get(pid, 0.0) + float(mov.quantity)
        elif mov.type == "Salida":
            total_salidas += 1
            out_counts[pid] = out_counts.get(pid, 0) + 1
            stock_map[pid] = stock_map.get(pid, 0.0) - float(mov.quantity)

    total_value = 0.0
    stats: list[DashboardProductStat] = []
    for prod in products:
        qty = stock_map.get(prod.id, 0.0)
        total_value += qty * float(prod.cost or 0.0)
        min_qty = prod.min_quantity if prod.min_quantity is not None else 5
        max_qty = prod.max_quantity if prod.max_quantity is not None else 100
        stats.append(
            DashboardProductStat(
                id=prod.id,
                code=prod.code,
                name=prod.name,
                type=prod.type,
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
        total_value=total_value if include_value else None,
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
    """Calcula el balance de entradas y salidas en unidades y área (m²) por producto."""
    if not show_all and (not start_date or not end_date):
        return []

    raw_movements = db.scalars(
        select(Movement).order_by(Movement.date.desc(), Movement.created_at.desc())
    ).all()
    if not show_all:
        raw_movements = _filter_by_date_range(raw_movements, start_date, end_date)

    products = {p.id: p for p in db.scalars(select(Product)).all()}
    buckets: dict[str, dict[str, float | str]] = {}

    for mov in raw_movements:
        prod = products.get(mov.product_id)
        if mov.product_id not in buckets:
            buckets[mov.product_id] = {
                "product_id": mov.product_id,
                "code": prod.code if prod else "-",
                "product_name": mov.product_name,
                "qty_in": 0.0,
                "qty_out": 0.0,
                "area_in": 0.0,
                "area_out": 0.0,
            }

        height = float(mov.height or 0.0)
        width = float(mov.width or 0.0)
        area_multiplier = float(mov.quantity or 0.0)

        if height > 0 and width > 0:
            if area_multiplier == 0:
                area_multiplier = 1.0
        elif prod and prod.type == "Plancha":
            height = float(prod.height or 0.0)
            width = float(prod.width or 0.0)

        movement_area = height * width * area_multiplier
        entry = buckets[mov.product_id]

        if mov.type == "Ingreso":
            entry["qty_in"] = float(entry["qty_in"]) + float(mov.quantity)
            entry["area_in"] = float(entry["area_in"]) + movement_area
        elif mov.type == "Salida":
            entry["qty_out"] = float(entry["qty_out"]) + float(mov.quantity)
            entry["area_out"] = float(entry["area_out"]) + movement_area

    result: list[DifferenceItem] = []
    for item in buckets.values():
        qty_in = float(item["qty_in"])
        qty_out = float(item["qty_out"])
        area_in = float(item["area_in"])
        area_out = float(item["area_out"])
        result.append(
            DifferenceItem(
                product_id=str(item["product_id"]),
                code=str(item["code"]),
                product_name=str(item["product_name"]),
                qty_in=qty_in,
                qty_out=qty_out,
                qty_diff=qty_in - qty_out,
                area_in=area_in,
                area_out=area_out,
                area_diff=area_in - area_out,
            )
        )
    return result
