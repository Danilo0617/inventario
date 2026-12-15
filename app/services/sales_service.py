from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory import (
    Almacen,
    Cliente,
    DetalleFactura,
    DetalleOrdenVenta,
    EncabezadoFactura,
    Kardex,
    OrdenVenta,
    Persona,
    Producto,
    Stock,
    TipoMovimiento,
)
from app.schemas.sale import (
    CustomerCreate,
    CustomerOut,
    InvoiceCreate,
    InvoiceItemOut,
    InvoiceOut,
    PendingExitOut,
    SaleCreate,
    SaleItemOut,
    SaleOut,
)
from app.services.inventory_service import (
    EntityNotFoundError,
    ValidationBusinessError,
    _recalculate_warehouse_product_kardex,
    _resolve_almacen,
    is_area_unit,
)
from app.utils import ensure_utc, format_currency, format_datetime, format_number


class SaleConflictError(Exception):
    """Error lanzado cuando una orden o factura no admite la operación por su estado actual."""


def _to_customer_out(customer: Cliente) -> CustomerOut:
    """Convierte un registro Cliente + Persona a CustomerOut."""
    persona = customer.persona
    tipo_doc = persona.tipo_documento if persona else "NIT"
    num_doc = persona.numero_documento if persona else "-"
    return CustomerOut(
        id=customer.id,
        codigo=customer.codigo,
        nombre_completo=customer.nombre_completo,
        tipo_persona=persona.tipo_persona if persona else "NATURAL",
        tipo_documento=tipo_doc,
        numero_documento=num_doc,
        email=persona.email if persona else None,
        telefono=persona.telefono if persona else None,
        direccion=persona.direccion if persona else None,
        limite_credito=float(customer.limite_credito or 0),
        dias_credito=int(customer.dias_credito or 0),
        activo=bool(customer.activo),
    )


def _to_invoice_out(invoice: EncabezadoFactura) -> InvoiceOut:
    """Convierte un EncabezadoFactura ORM a InvoiceOut."""
    cliente = invoice.cliente
    persona = cliente.persona if cliente else None
    doc_str = (
        f"{persona.tipo_documento}: {persona.numero_documento}"
        if persona
        else (cliente.codigo if cliente else "-")
    )
    items = [
        InvoiceItemOut(
            id=det.id,
            tipo_item=det.tipo_item or ("SERVICIO" if det.producto_id is None else "PRODUCTO"),
            producto_id=det.producto_id,
            product_sku=(
                "SERVICIO"
                if (det.tipo_item == "SERVICIO" or det.producto_id is None)
                else (det.producto.sku if det.producto else "-")
            ),
            descripcion=det.descripcion,
            cantidad=float(det.cantidad or 0),
            precio_unitario=float(det.precio_unitario or 0),
            descuento=float(det.descuento or 0),
            impuesto_porcentaje=float(det.impuesto_porcentaje or 0),
            impuesto_monto=float(det.impuesto_monto or 0),
            subtotal=float(det.subtotal or 0),
            total_linea=float(det.total_linea or 0),
        )
        for det in invoice.detalles
    ]
    return InvoiceOut(
        id=invoice.id,
        serie=invoice.serie,
        numero_factura=invoice.numero_factura,
        orden_venta_id=invoice.orden_venta_id,
        numero_orden=invoice.orden_venta.numero_orden if invoice.orden_venta else None,
        cliente_id=invoice.cliente_id,
        cliente_nombre=cliente.nombre_completo if cliente else "-",
        cliente_documento=doc_str,
        cliente_direccion=persona.direccion if persona else None,
        usuario_id=invoice.usuario_id,
        usuario_nombre=invoice.usuario.name if invoice.usuario else "-",
        fecha_emision=ensure_utc(invoice.fecha_emision),
        fecha_vencimiento=invoice.fecha_vencimiento,
        metodo_pago=invoice.metodo_pago,
        estado=invoice.estado,
        subtotal=float(invoice.subtotal or 0),
        impuestos=float(invoice.impuestos or 0),
        descuento=float(invoice.descuento or 0),
        total=float(invoice.total or 0),
        observaciones=invoice.observaciones,
        detalles=items,
    )


def _to_sale_out(orden: OrdenVenta) -> SaleOut:
    """Convierte una OrdenVenta ORM con sus detalles y factura opcional a SaleOut."""
    cliente = orden.cliente
    persona = cliente.persona if cliente else None
    doc_str = (
        f"{persona.tipo_documento}: {persona.numero_documento}"
        if persona
        else (cliente.codigo if cliente else "-")
    )
    detalles = []
    for det in orden.detalles:
        is_service = det.tipo_item == "SERVICIO" or det.producto_id is None
        detalles.append(
            SaleItemOut(
                id=det.id,
                tipo_item="SERVICIO" if is_service else "PRODUCTO",
                producto_id=det.producto_id,
                kardex_id=det.kardex_id,
                product_sku="SERVICIO" if is_service else (det.producto.sku if det.producto else "-"),
                product_name=(
                    (det.descripcion or "Servicio adicional")
                    if is_service
                    else (
                        det.descripcion
                        or (det.producto.nombre if det.producto else "-")
                    )
                ),
                unit_abbr=(
                    "srv"
                    if is_service
                    else (
                        det.producto.unidad_medida.abreviatura
                        if det.producto and det.producto.unidad_medida
                        else "u"
                    )
                ),
                cantidad=float(det.cantidad or 0),
                precio_unitario=float(det.precio_unitario or 0),
                descuento=float(det.descuento or 0),
                impuesto_porcentaje=float(det.impuesto_porcentaje or 0),
                subtotal=float(det.subtotal or 0),
            )
        )
    return SaleOut(
        id=orden.id,
        numero_orden=orden.numero_orden,
        cliente_id=orden.cliente_id,
        cliente_nombre=cliente.nombre_completo if cliente else "-",
        cliente_documento=doc_str,
        almacen_id=orden.almacen_id,
        almacen_nombre=orden.almacen.nombre if orden.almacen else "-",
        usuario_id=orden.usuario_id,
        usuario_nombre=orden.usuario.name if orden.usuario else "-",
        fecha_orden=ensure_utc(orden.fecha_orden),
        estado=orden.estado,
        subtotal=float(orden.subtotal or 0),
        impuestos=float(orden.impuestos or 0),
        descuento=float(orden.descuento or 0),
        total=float(orden.total or 0),
        observaciones=orden.observaciones,
        detalles=detalles,
        factura=_to_invoice_out(orden.factura) if orden.factura else None,
    )


def list_customers(db: Session) -> list[CustomerOut]:
    """Lista clientes activos priorizando Consumidor Final (CF)."""
    rows = db.scalars(
        select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.id.asc())
    ).all()
    rows.sort(key=lambda c: (0 if c.codigo == "CF" else 1, c.nombre_completo.lower()))
    return [_to_customer_out(c) for c in rows]


def _next_customer_code(db: Session) -> str:
    """Genera el siguiente código secuencial CLI-NNNN disponible."""
    existing = db.scalars(
        select(Cliente.codigo).where(Cliente.codigo.like("CLI-%"))
    ).all()
    max_num = 0
    for code in existing:
        tail = code.replace("CLI-", "", 1)
        if tail.isdigit():
            max_num = max(max_num, int(tail))
    return f"CLI-{max_num + 1:04d}"


def create_customer(db: Session, data: CustomerCreate) -> CustomerOut:
    """Registra un nuevo cliente validando identidad natural/jurídica y unicidad."""
    tipo_doc = data.tipo_documento.strip().upper()
    num_doc = data.numero_documento.strip()
    if not num_doc:
        raise ValidationBusinessError("El número de documento o NIT es obligatorio.")

    nombres = data.nombres.strip() if data.nombres and data.nombres.strip() else None
    apellidos = data.apellidos.strip() if data.apellidos and data.apellidos.strip() else None
    razon_social = (
        data.razon_social.strip() if data.razon_social and data.razon_social.strip() else None
    )
    if data.tipo_persona == "NATURAL" and not nombres:
        raise ValidationBusinessError("Los nombres son obligatorios para persona natural.")
    if data.tipo_persona == "JURIDICA" and not razon_social:
        raise ValidationBusinessError("La razón social es obligatoria para persona jurídica.")

    email_clean = data.email.strip().lower() if data.email and data.email.strip() else None
    if email_clean:
        dup_email = db.scalar(
            select(Persona).where(func.lower(Persona.email) == email_clean)
        )
        if dup_email is not None:
            raise ValidationBusinessError(
                f"Ya existe una persona registrada con el correo '{email_clean}'."
            )

    codigo = (
        data.codigo.strip().upper()
        if data.codigo and data.codigo.strip()
        else _next_customer_code(db)
    )
    if db.scalar(select(Cliente).where(func.upper(Cliente.codigo) == codigo)) is not None:
        raise ValidationBusinessError(f"Ya existe un cliente con el código '{codigo}'.")

    persona = db.scalar(
        select(Persona).where(
            Persona.tipo_documento == tipo_doc,
            func.lower(Persona.numero_documento) == num_doc.lower(),
        )
    )
    if persona is not None:
        if db.scalar(select(Cliente).where(Cliente.persona_id == persona.id)) is not None:
            raise ValidationBusinessError(
                f"Ya existe un cliente con {tipo_doc} '{num_doc}'."
            )
    else:
        persona = Persona(
            tipo_persona=data.tipo_persona,
            tipo_documento=tipo_doc,
            numero_documento=num_doc,
            nombres=nombres,
            apellidos=apellidos,
            razon_social=razon_social,
            email=email_clean,
            telefono=data.telefono.strip() if data.telefono and data.telefono.strip() else None,
            direccion=data.direccion.strip() if data.direccion and data.direccion.strip() else None,
            activo=True,
        )
        db.add(persona)
        db.flush()

    customer = Cliente(
        persona_id=persona.id,
        codigo=codigo,
        limite_credito=Decimal(str(round(data.limite_credito, 2))),
        dias_credito=int(data.dias_credito),
        notas=data.notas.strip() if data.notas and data.notas.strip() else None,
        activo=True,
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return _to_customer_out(customer)


def _next_order_number(db: Session) -> str:
    """Genera el siguiente número correlativo de orden de venta (OV-YYYY-NNNN)."""
    year = datetime.now(timezone.utc).year
    prefix = f"OV-{year}-"
    existing = db.scalars(
        select(OrdenVenta.numero_orden).where(OrdenVenta.numero_orden.like(f"{prefix}%"))
    ).all()
    max_seq = 0
    for code in existing:
        tail = code.replace(prefix, "", 1)
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f"{prefix}{max_seq + 1:04d}"


def _next_invoice_number(db: Session, serie: str) -> str:
    """Genera el siguiente correlativo numérico de 6 dígitos para la serie dada."""
    existing = db.scalars(
        select(EncabezadoFactura.numero_factura).where(EncabezadoFactura.serie == serie)
    ).all()
    max_seq = 0
    for num in existing:
        if num.isdigit():
            max_seq = max(max_seq, int(num))
    return f"{max_seq + 1:06d}"


def _resolve_customer(db: Session, cliente_id: int | None) -> Cliente:
    """Resuelve el cliente seleccionado o Consumidor Final por defecto."""
    if cliente_id is not None:
        customer = db.get(Cliente, cliente_id)
        if customer is None or not customer.activo:
            raise ValidationBusinessError("El cliente seleccionado no existe o está inactivo.")
        return customer

    default_customer = db.scalar(
        select(Cliente).where(Cliente.codigo == "CF", Cliente.activo.is_(True))
    )
    if default_customer is None:
        default_customer = db.scalar(
            select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.id.asc())
        )
    if default_customer is None:
        raise ValidationBusinessError("No hay clientes activos registrados.")
    return default_customer


def _create_invoice_record(
    db: Session,
    orden: OrdenVenta,
    data: InvoiceCreate,
    user_id: int,
) -> EncabezadoFactura:
    """Genera el encabezado y detalle de factura para una orden de venta existente."""
    serie = (data.serie or "A").strip().upper()
    if not serie:
        raise ValidationBusinessError("La serie de factura es obligatoria.")

    numero_factura = _next_invoice_number(db, serie)
    estado = (
        "PAGADA"
        if data.marcar_pagada and data.metodo_pago != "CREDITO"
        else "EMITIDA"
    )
    obs = data.observaciones.strip() if data.observaciones and data.observaciones.strip() else None

    invoice = EncabezadoFactura(
        serie=serie,
        numero_factura=numero_factura,
        orden_venta_id=orden.id,
        cliente_id=orden.cliente_id,
        usuario_id=user_id,
        fecha_vencimiento=data.fecha_vencimiento,
        metodo_pago=data.metodo_pago,
        estado=estado,
        subtotal=orden.subtotal,
        impuestos=orden.impuestos,
        descuento=orden.descuento,
        total=orden.total,
        observaciones=obs,
    )
    db.add(invoice)
    db.flush()

    for det in orden.detalles:
        base = float(det.subtotal or 0)
        tax_pct = float(det.impuesto_porcentaje or 0)
        tax_amt = round(base * (tax_pct / 100.0), 2)
        total_linea = round(base + tax_amt, 2)
        is_service = det.tipo_item == "SERVICIO" or det.producto_id is None
        line_desc = (
            (det.descripcion or "Servicio adicional")
            if is_service
            else (
                det.descripcion
                or (det.producto.nombre if det.producto else f"Producto #{det.producto_id}")
            )
        )
        db.add(
            DetalleFactura(
                factura_id=invoice.id,
                producto_id=det.producto_id,
                tipo_item="SERVICIO" if is_service else "PRODUCTO",
                descripcion=line_desc[:255],
                cantidad=det.cantidad,
                precio_unitario=det.precio_unitario,
                descuento=det.descuento,
                impuesto_porcentaje=det.impuesto_porcentaje,
                impuesto_monto=Decimal(str(tax_amt)),
                subtotal=det.subtotal,
                total_linea=Decimal(str(total_linea)),
            )
        )

    orden.estado = "FACTURADA"
    db.add(orden)
    db.flush()
    return invoice


def list_sales(
    db: Session,
    search: str | None = None,
    estado: str | None = None,
) -> list[SaleOut]:
    """Lista órdenes de venta ordenadas de más reciente a más antigua."""
    stmt = select(OrdenVenta).order_by(OrdenVenta.fecha_orden.desc(), OrdenVenta.id.desc())
    if estado and estado != "Todas":
        stmt = stmt.where(OrdenVenta.estado == estado.upper())

    rows = db.scalars(stmt).all()
    if search and search.strip():
        needle = search.strip().lower()
        filtered: list[OrdenVenta] = []
        for row in rows:
            invoice_ref = (
                f"{row.factura.serie}-{row.factura.numero_factura}".lower()
                if row.factura
                else ""
            )
            cust_name = row.cliente.nombre_completo.lower() if row.cliente else ""
            if (
                needle in row.numero_orden.lower()
                or needle in cust_name
                or needle in invoice_ref
                or (row.almacen and needle in row.almacen.nombre.lower())
            ):
                filtered.append(row)
        rows = filtered

    return [_to_sale_out(r) for r in rows]


def get_sale(db: Session, sale_id: int) -> SaleOut:
    """Obtiene una orden de venta por su ID."""
    orden = db.get(OrdenVenta, sale_id)
    if orden is None:
        raise EntityNotFoundError("Orden de venta no encontrada.")
    return _to_sale_out(orden)


def list_pending_exits(
    db: Session,
    almacen_id: int | None = None,
) -> list[PendingExitOut]:
    """Lista salidas de Kardex disponibles (sin vincular a una orden de venta)."""
    stmt = (
        select(Kardex)
        .join(Kardex.tipo_movimiento)
        .where(
            TipoMovimiento.codigo == "SALIDA",
            Kardex.referencia_id.is_(None),
        )
        .order_by(Kardex.fecha_movimiento.desc(), Kardex.id.desc())
    )
    if almacen_id is not None:
        stmt = stmt.where(Kardex.almacen_id == almacen_id)

    rows = db.scalars(stmt).all()
    result: list[PendingExitOut] = []
    for row in rows:
        prod = row.producto
        unit = prod.unidad_medida if prod else None
        result.append(
            PendingExitOut(
                id=row.id,
                fecha=ensure_utc(row.fecha_movimiento),
                product_id=row.producto_id,
                product_sku=prod.sku if prod else "-",
                product_name=prod.nombre if prod else "-",
                unit_abbr=unit.abreviatura if unit else "u",
                es_medida=is_area_unit(unit),
                alto=float(row.alto) if row.alto is not None else None,
                ancho=float(row.ancho) if row.ancho is not None else None,
                area=float(row.area) if row.area is not None else None,
                almacen_id=row.almacen_id,
                almacen_nombre=row.almacen.nombre if row.almacen else "-",
                quantity=float(row.cantidad or 0),
                suggested_price=float(prod.precio_venta or 0) if prod else 0.0,
                tax_pct=float(prod.impuesto_porcentaje or 0) if prod else 0.0,
                notes=row.observaciones,
            )
        )
    return result


def list_invoices(
    db: Session,
    search: str | None = None,
    estado: str | None = None,
) -> list[InvoiceOut]:
    """Lista todas las facturas emitidas ordenadas de más reciente a más antigua."""
    stmt = select(EncabezadoFactura).order_by(
        EncabezadoFactura.fecha_emision.desc(),
        EncabezadoFactura.id.desc(),
    )
    if estado and estado != "Todas":
        stmt = stmt.where(EncabezadoFactura.estado == estado.upper())

    rows = db.scalars(stmt).all()
    if search and search.strip():
        needle = search.strip().lower()
        filtered: list[EncabezadoFactura] = []
        for row in rows:
            num_ref = f"{row.serie}-{row.numero_factura}".lower()
            orden_ref = row.orden_venta.numero_orden.lower() if row.orden_venta else ""
            cust_name = row.cliente.nombre_completo.lower() if row.cliente else ""
            if (
                needle in num_ref
                or needle in orden_ref
                or needle in cust_name
                or needle in row.metodo_pago.lower()
            ):
                filtered.append(row)
        rows = filtered

    return [_to_invoice_out(r) for r in rows]


def get_invoice(db: Session, invoice_id: int) -> InvoiceOut:
    """Obtiene una factura emitida por su ID."""
    invoice = db.get(EncabezadoFactura, invoice_id)
    if invoice is None:
        raise EntityNotFoundError("Factura no encontrada.")
    return _to_invoice_out(invoice)


def create_sale(db: Session, data: SaleCreate, user_id: int) -> SaleOut:
    """Crea una orden de venta, descuenta stock en Kardex y emite factura si se solicita."""
    if not data.items:
        raise ValidationBusinessError("Debes agregar al menos un producto a la venta.")

    customer = _resolve_customer(db, data.cliente_id)
    almacen = _resolve_almacen(db, data.almacen_id, None)
    tipo_salida = db.scalar(select(TipoMovimiento).where(TipoMovimiento.codigo == "SALIDA"))
    if tipo_salida is None:
        raise ValidationBusinessError("Tipo de movimiento 'SALIDA' no configurado.")

    seen_kardex_ids: set[int] = set()
    prepared_lines: list[dict[str, object]] = []
    sum_subtotal = 0.0
    sum_discount = 0.0
    sum_taxes = 0.0

    for item in data.items:
        if item.kardex_id is not None:
            if item.kardex_id in seen_kardex_ids:
                raise ValidationBusinessError(
                    f"La salida #{item.kardex_id} ya fue agregada a esta venta."
                )
            seen_kardex_ids.add(item.kardex_id)

            kardex_row = db.get(Kardex, item.kardex_id)
            if kardex_row is None:
                raise EntityNotFoundError(f"Salida #{item.kardex_id} no encontrada.")
            tipo_code = kardex_row.tipo_movimiento.codigo if kardex_row.tipo_movimiento else ""
            if tipo_code != "SALIDA":
                raise ValidationBusinessError(
                    f"El movimiento #{item.kardex_id} no corresponde a una salida."
                )
            if kardex_row.referencia_id is not None:
                raise ValidationBusinessError(
                    f"La salida #{item.kardex_id} ya está vinculada a otra venta."
                )

            product = kardex_row.producto
            if product is None or not product.activo:
                raise EntityNotFoundError("El producto de la salida seleccionada no está disponible.")

            qty = float(kardex_row.cantidad or 0)
            if qty <= 0:
                raise ValidationBusinessError("La cantidad de la salida seleccionada debe ser mayor a cero.")

            desc = (item.descripcion or "").strip()
            if not desc:
                if kardex_row.alto and kardex_row.ancho:
                    desc = (
                        f"{product.nombre} "
                        f"({format_number(float(kardex_row.alto))}m × {format_number(float(kardex_row.ancho))}m)"
                    )
                else:
                    desc = product.nombre

            unit_price = (
                float(item.precio_unitario)
                if item.precio_unitario is not None
                else float(product.precio_venta or 0.0)
            )
            tax_pct = (
                float(item.impuesto_porcentaje)
                if item.impuesto_porcentaje is not None
                else float(product.impuesto_porcentaje or 0.0)
            )
            line_gross = round(qty * unit_price, 2)
            line_disc = round(float(item.descuento or 0.0), 2)
            if line_disc > line_gross:
                raise ValidationBusinessError(
                    f"El descuento de '{desc}' no puede exceder su importe (Q{format_currency(line_gross)})."
                )

            line_base = round(line_gross - line_disc, 2)
            line_tax = round(line_base * (tax_pct / 100.0), 2)
            sum_subtotal = round(sum_subtotal + line_base, 2)
            sum_discount = round(sum_discount + line_disc, 2)
            sum_taxes = round(sum_taxes + line_tax, 2)

            prepared_lines.append(
                {
                    "tipo_item": "PRODUCTO",
                    "product": product,
                    "kardex_row": kardex_row,
                    "descripcion": desc[:255],
                    "qty": qty,
                    "alto": kardex_row.alto,
                    "ancho": kardex_row.ancho,
                    "area": kardex_row.area,
                    "unit_price": unit_price,
                    "discount": line_disc,
                    "tax_pct": tax_pct,
                    "line_base": line_base,
                }
            )
            continue

        if item.tipo_item == "SERVICIO":
            desc = (item.descripcion or "").strip()
            if not desc:
                raise ValidationBusinessError("Debes ingresar la descripción del servicio.")
            qty = float(item.quantity) if item.quantity is not None else 1.0
            if qty <= 0:
                raise ValidationBusinessError(
                    f"La cantidad del servicio '{desc}' debe ser mayor que cero."
                )
            unit_price = float(item.precio_unitario or 0.0)
            tax_pct = float(item.impuesto_porcentaje if item.impuesto_porcentaje is not None else 0.0)
            line_gross = round(qty * unit_price, 2)
            line_disc = round(float(item.descuento or 0.0), 2)
            if line_disc > line_gross:
                raise ValidationBusinessError(
                    f"El descuento del servicio '{desc}' no puede exceder su importe (Q{format_currency(line_gross)})."
                )

            line_base = round(line_gross - line_disc, 2)
            line_tax = round(line_base * (tax_pct / 100.0), 2)
            sum_subtotal = round(sum_subtotal + line_base, 2)
            sum_discount = round(sum_discount + line_disc, 2)
            sum_taxes = round(sum_taxes + line_tax, 2)

            prepared_lines.append(
                {
                    "tipo_item": "SERVICIO",
                    "product": None,
                    "kardex_row": None,
                    "descripcion": desc[:255],
                    "qty": qty,
                    "alto": None,
                    "ancho": None,
                    "area": None,
                    "unit_price": unit_price,
                    "discount": line_disc,
                    "tax_pct": tax_pct,
                    "line_base": line_base,
                }
            )
            continue

        if item.product_id is None:
            raise ValidationBusinessError("Debes seleccionar un producto válido en cada línea.")

        product = db.get(Producto, item.product_id)
        if product is None or not product.activo:
            raise EntityNotFoundError(f"Producto #{item.product_id} no encontrado o inactivo.")

        unit_is_area = is_area_unit(product.unidad_medida)
        has_any_measure = (item.alto is not None) or (item.ancho is not None)

        kardex_alto: Decimal | None = None
        kardex_ancho: Decimal | None = None
        kardex_area: Decimal | None = None

        if has_any_measure:
            if not unit_is_area:
                raise ValidationBusinessError(
                    f"El producto '{product.nombre}' no utiliza medidas en m²."
                )
            if item.alto is None or item.ancho is None or item.alto <= 0 or item.ancho <= 0:
                raise ValidationBusinessError(
                    "Debes indicar tanto alto como ancho mayores a cero."
                )
            computed_area = round(float(item.alto) * float(item.ancho) * float(item.piezas), 4)
            qty = float(item.quantity) if item.quantity is not None else round(computed_area, 3)
            kardex_alto = Decimal(str(round(float(item.alto), 3)))
            kardex_ancho = Decimal(str(round(float(item.ancho), 3)))
            kardex_area = Decimal(str(computed_area))
        else:
            if item.quantity is None or item.quantity <= 0:
                raise ValidationBusinessError(
                    f"La cantidad para '{product.nombre}' debe ser mayor que cero."
                )
            qty = float(item.quantity)
            if unit_is_area:
                kardex_area = Decimal(str(round(qty, 4)))

        unit_price = (
            float(item.precio_unitario)
            if item.precio_unitario is not None
            else float(product.precio_venta or 0.0)
        )
        tax_pct = (
            float(item.impuesto_porcentaje)
            if item.impuesto_porcentaje is not None
            else float(product.impuesto_porcentaje or 0.0)
        )
        line_gross = round(qty * unit_price, 2)
        line_disc = round(float(item.descuento or 0.0), 2)
        if line_disc > line_gross:
            raise ValidationBusinessError(
                f"El descuento de '{product.nombre}' no puede exceder su importe (Q{format_currency(line_gross)})."
            )

        line_base = round(line_gross - line_disc, 2)
        line_tax = round(line_base * (tax_pct / 100.0), 2)

        sum_subtotal = round(sum_subtotal + line_base, 2)
        sum_discount = round(sum_discount + line_disc, 2)
        sum_taxes = round(sum_taxes + line_tax, 2)

        prod_desc = product.nombre[:255]
        if kardex_alto is not None and kardex_ancho is not None:
            prod_desc = (
                f"{product.nombre} "
                f"({format_number(float(kardex_alto))}m × {format_number(float(kardex_ancho))}m)"
            )[:255]

        prepared_lines.append(
            {
                "tipo_item": "PRODUCTO",
                "product": product,
                "kardex_row": None,
                "descripcion": prod_desc,
                "qty": qty,
                "alto": kardex_alto,
                "ancho": kardex_ancho,
                "area": kardex_area,
                "unit_price": unit_price,
                "discount": line_disc,
                "tax_pct": tax_pct,
                "line_base": line_base,
            }
        )

    total_orden = round(sum_subtotal + sum_taxes, 2)
    orden = OrdenVenta(
        numero_orden=_next_order_number(db),
        cliente_id=customer.id,
        almacen_id=almacen.id,
        usuario_id=user_id,
        estado="CONFIRMADA",
        subtotal=Decimal(str(sum_subtotal)),
        impuestos=Decimal(str(sum_taxes)),
        descuento=Decimal(str(sum_discount)),
        total=Decimal(str(total_orden)),
        observaciones=data.observaciones.strip() if data.observaciones and data.observaciones.strip() else None,
    )
    db.add(orden)
    db.flush()

    try:
        for line in prepared_lines:
            qty = float(line["qty"])
            tipo_item = str(line["tipo_item"])
            product = line["product"]
            linked_kardex = line.get("kardex_row")

            db.add(
                DetalleOrdenVenta(
                    orden_venta_id=orden.id,
                    producto_id=product.id if isinstance(product, Producto) else None,
                    kardex_id=linked_kardex.id if isinstance(linked_kardex, Kardex) else None,
                    tipo_item=tipo_item,
                    descripcion=str(line["descripcion"]),
                    cantidad=Decimal(str(round(qty, 3))),
                    precio_unitario=Decimal(str(round(float(line["unit_price"]), 2))),
                    descuento=Decimal(str(round(float(line["discount"]), 2))),
                    impuesto_porcentaje=Decimal(str(round(float(line["tax_pct"]), 2))),
                    subtotal=Decimal(str(round(float(line["line_base"]), 2))),
                )
            )

            if tipo_item == "SERVICIO" or not isinstance(product, Producto):
                continue

            if isinstance(linked_kardex, Kardex):
                # Salida ya descontó stock al crearse; solo la vinculamos a esta orden
                linked_kardex.referencia_tipo = "ORDEN_VENTA"
                linked_kardex.referencia_id = orden.id
                db.add(linked_kardex)
                continue

            stock_row = db.scalar(
                select(Stock).where(
                    Stock.almacen_id == almacen.id,
                    Stock.producto_id == product.id,
                )
            )
            unit_cost = (
                float(stock_row.costo_promedio)
                if stock_row is not None and float(stock_row.costo_promedio or 0) > 0
                else float(product.costo_unitario or 0.0)
            )
            kardex_entry = Kardex(
                almacen_id=almacen.id,
                producto_id=product.id,
                tipo_movimiento_id=tipo_salida.id,
                usuario_id=user_id,
                cantidad=Decimal(str(round(qty, 3))),
                alto=line["alto"],
                ancho=line["ancho"],
                area=line["area"],
                costo_unitario=Decimal(str(round(unit_cost, 4))),
                costo_total=Decimal(str(round(qty * unit_cost, 4))),
                stock_anterior=Decimal("0"),
                stock_posterior=Decimal("0"),
                referencia_tipo="ORDEN_VENTA",
                referencia_id=orden.id,
                observaciones=f"Venta {orden.numero_orden} - {customer.nombre_completo}",
            )
            db.add(kardex_entry)
            db.flush()
            _recalculate_warehouse_product_kardex(db, almacen.id, product.id)

        db.flush()
        if data.emitir_factura:
            db.refresh(orden)
            _create_invoice_record(
                db,
                orden,
                InvoiceCreate(
                    serie=data.serie,
                    metodo_pago=data.metodo_pago,
                    fecha_vencimiento=data.fecha_vencimiento,
                    observaciones=data.observaciones,
                    marcar_pagada=data.marcar_pagada,
                ),
                user_id=user_id,
            )
    except (ValidationBusinessError, SaleConflictError):
        db.rollback()
        raise

    db.commit()
    db.refresh(orden)
    return _to_sale_out(orden)


def emit_invoice_for_sale(
    db: Session,
    sale_id: int,
    data: InvoiceCreate,
    user_id: int,
) -> InvoiceOut:
    """Emite la factura de una orden de venta existente que aún no ha sido facturada."""
    orden = db.get(OrdenVenta, sale_id)
    if orden is None:
        raise EntityNotFoundError("Orden de venta no encontrada.")
    if orden.estado == "CANCELADA":
        raise SaleConflictError("No se puede facturar una venta anulada.")
    if orden.factura is not None or orden.estado == "FACTURADA":
        raise SaleConflictError("Esta orden de venta ya cuenta con una factura emitida.")

    invoice = _create_invoice_record(db, orden, data, user_id=user_id)
    db.commit()
    db.refresh(invoice)
    return _to_invoice_out(invoice)


def mark_invoice_paid(db: Session, invoice_id: int) -> InvoiceOut:
    """Marca una factura emitida o parcial como pagada."""
    invoice = db.get(EncabezadoFactura, invoice_id)
    if invoice is None:
        raise EntityNotFoundError("Factura no encontrada.")
    if invoice.estado == "ANULADA":
        raise SaleConflictError("No se puede marcar como pagada una factura anulada.")
    if invoice.estado == "PAGADA":
        return _to_invoice_out(invoice)

    invoice.estado = "PAGADA"
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return _to_invoice_out(invoice)


def cancel_sale(db: Session, sale_id: int, user_id: int) -> SaleOut:
    """Anula una orden de venta (y su factura si existe) devolviendo el stock a Kardex."""
    orden = db.get(OrdenVenta, sale_id)
    if orden is None:
        raise EntityNotFoundError("Orden de venta no encontrada.")
    if orden.estado == "CANCELADA":
        raise SaleConflictError("Esta orden de venta ya fue anulada.")

    tipo_entrada = db.scalar(select(TipoMovimiento).where(TipoMovimiento.codigo == "ENTRADA"))
    if tipo_entrada is None:
        raise ValidationBusinessError("Tipo de movimiento 'ENTRADA' no configurado.")

    original_kardex = db.scalars(
        select(Kardex).where(
            Kardex.referencia_tipo == "ORDEN_VENTA",
            Kardex.referencia_id == orden.id,
        )
    ).all()
    kardex_by_prod = {k.producto_id: k for k in original_kardex}

    for det in orden.detalles:
        if det.producto_id is None or det.tipo_item == "SERVICIO":
            continue
        if det.kardex_id is not None:
            linked = db.get(Kardex, det.kardex_id)
            if linked is not None and linked.referencia_id == orden.id:
                linked.referencia_tipo = "MANUAL"
                linked.referencia_id = None
                db.add(linked)
            continue
        orig = kardex_by_prod.get(det.producto_id)
        qty = float(det.cantidad or 0)
        unit_cost = (
            float(orig.costo_unitario)
            if orig
            else (float(det.producto.costo_unitario or 0) if det.producto else 0.0)
        )
        db.add(
            Kardex(
                almacen_id=orden.almacen_id,
                producto_id=det.producto_id,
                tipo_movimiento_id=tipo_entrada.id,
                usuario_id=user_id,
                cantidad=det.cantidad,
                alto=orig.alto if orig else None,
                ancho=orig.ancho if orig else None,
                area=orig.area if orig else None,
                costo_unitario=Decimal(str(round(unit_cost, 4))),
                costo_total=Decimal(str(round(qty * unit_cost, 4))),
                stock_anterior=Decimal("0"),
                stock_posterior=Decimal("0"),
                referencia_tipo="CANCELACION_VENTA",
                referencia_id=orden.id,
                observaciones=f"Anulación de venta {orden.numero_orden}",
            )
        )
        db.flush()
        _recalculate_warehouse_product_kardex(db, orden.almacen_id, det.producto_id)

    orden.estado = "CANCELADA"
    db.add(orden)
    if orden.factura is not None:
        orden.factura.estado = "ANULADA"
        db.add(orden.factura)

    db.commit()
    db.refresh(orden)
    return _to_sale_out(orden)


def build_invoice_pdf(invoice: InvoiceOut) -> bytes:
    """Genera el comprobante PDF de la factura emitida."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "InvoiceTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#001f3f"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "InvoiceSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    cell_style = ParagraphStyle(
        "InvoiceCell",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1e293b"),
    )

    elements: list[object] = [
        Paragraph(f"DAYMSTOCK - FACTURA SERIE {escape(invoice.serie)} No. {escape(invoice.numero_factura)}", title_style),
        Paragraph(
            f"Estado: <b>{escape(invoice.estado)}</b> | "
            f"Fecha de emisión: {escape(format_datetime(invoice.fecha_emision))} | "
            f"Método de pago: {escape(invoice.metodo_pago)}"
            + (f" | Orden: {escape(invoice.numero_orden)}" if invoice.numero_orden else ""),
            subtitle_style,
        ),
        Paragraph(
            f"<b>Cliente:</b> {escape(invoice.cliente_nombre)} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Documento:</b> {escape(invoice.cliente_documento)}"
            + (f"<br/><b>Dirección:</b> {escape(invoice.cliente_direccion)}" if invoice.cliente_direccion else ""),
            cell_style,
        ),
        Spacer(1, 12),
    ]

    table_data: list[list[object]] = [
        ["SKU", "Descripción", "Cant.", "Precio (Q)", "Desc. (Q)", "IVA (Q)", "Total (Q)"]
    ]
    for item in invoice.detalles:
        table_data.append(
            [
                item.product_sku,
                Paragraph(escape(item.descripcion), cell_style),
                format_number(item.cantidad),
                f"Q{format_currency(item.precio_unitario)}",
                f"Q{format_currency(item.descuento)}",
                f"Q{format_currency(item.impuesto_monto)}",
                f"Q{format_currency(item.total_linea)}",
            ]
        )

    items_table = Table(
        table_data,
        colWidths=[70, 190, 50, 62, 56, 56, 66],
        repeatRows=1,
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#001f3f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 12))

    totals_data = [
        ["Subtotal gravable", f"Q{format_currency(invoice.subtotal)}"],
        ["Descuento aplicado", f"Q{format_currency(invoice.descuento)}"],
        ["Impuestos (IVA)", f"Q{format_currency(invoice.impuestos)}"],
        ["TOTAL FACTURA", f"Q{format_currency(invoice.total)}"],
    ]
    totals_table = Table(totals_data, colWidths=[150, 110], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eff6ff")),
                ("TEXTCOLOR", (0, -1), (-1, -1), colors.HexColor("#001f3f")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(totals_table)

    if invoice.observaciones:
        elements.append(Spacer(1, 10))
        elements.append(
            Paragraph(f"<b>Observaciones:</b> {escape(invoice.observaciones)}", cell_style)
        )

    doc.build(elements)
    return buffer.getvalue()
