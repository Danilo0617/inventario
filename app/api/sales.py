from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_api, require_roles
from app.models.inventory import Usuario
from app.schemas.sale import (
    CustomerCreate,
    CustomerOut,
    InvoiceCreate,
    InvoiceOut,
    PendingExitOut,
    SaleCreate,
    SaleOut,
)
from app.services.inventory_service import EntityNotFoundError, ValidationBusinessError
from app.services.sales_service import (
    SaleConflictError,
    build_invoice_pdf,
    cancel_sale,
    create_customer,
    create_sale,
    emit_invoice_for_sale,
    get_invoice,
    get_sale,
    list_customers,
    list_invoices,
    list_pending_exits,
    list_sales,
    mark_invoice_paid,
)

router = APIRouter(prefix="/sales", tags=["Ventas y Facturación"])


@router.get("/customers", response_model=list[CustomerOut])
def get_customers_api(
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[CustomerOut]:
    """Lista clientes activos registrados en el sistema."""
    return list_customers(db)


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def post_customer_api(
    payload: CustomerCreate,
    _current_user: Usuario = Depends(require_roles("Admon", "Encargado", "Empleado")),
    db: Session = Depends(get_db),
) -> CustomerOut:
    """Registra un nuevo cliente (Admon, Encargado o Empleado)."""
    try:
        return create_customer(db, payload)
    except ValidationBusinessError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.get("/pending-exits", response_model=list[PendingExitOut])
def get_pending_exits_api(
    almacen_id: int | None = Query(default=None),
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[PendingExitOut]:
    """Lista las salidas en Kardex pendientes de vincular a una venta."""
    return list_pending_exits(db, almacen_id=almacen_id)


@router.get("/invoices", response_model=list[InvoiceOut])
def get_invoices_api(
    search: str | None = Query(default=None),
    estado: str | None = Query(default=None),
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[InvoiceOut]:
    """Lista todas las facturas emitidas."""
    return list_invoices(db, search=search, estado=estado)


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice_api(
    invoice_id: int,
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Obtiene el detalle de una factura emitida."""
    try:
        return get_invoice(db, invoice_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/invoices/{invoice_id}/pay", response_model=InvoiceOut)
def post_invoice_pay_api(
    invoice_id: int,
    _current_user: Usuario = Depends(require_roles("Admon", "Encargado", "Empleado")),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Marca una factura como pagada (Admon, Encargado o Empleado)."""
    try:
        return mark_invoice_paid(db, invoice_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SaleConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/invoices/{invoice_id}/pdf")
def get_invoice_pdf_api(
    invoice_id: int,
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> Response:
    """Descarga el comprobante PDF de una factura."""
    try:
        invoice = get_invoice(db, invoice_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    pdf_bytes = build_invoice_pdf(invoice)
    filename = f"factura-{invoice.serie}-{invoice.numero_factura}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("", response_model=list[SaleOut])
def get_sales_api(
    search: str | None = Query(default=None),
    estado: str | None = Query(default=None),
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[SaleOut]:
    """Lista las órdenes de venta con sus líneas y estado de facturación."""
    return list_sales(db, search=search, estado=estado)


@router.post("", response_model=SaleOut, status_code=status.HTTP_201_CREATED)
def post_sale_api(
    payload: SaleCreate,
    current_user: Usuario = Depends(require_roles("Admon", "Encargado", "Empleado")),
    db: Session = Depends(get_db),
) -> SaleOut:
    """Registra una orden de venta, descuenta stock y opcionalmente emite factura."""
    try:
        return create_sale(db, payload, user_id=current_user.id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.get("/{sale_id}", response_model=SaleOut)
def get_sale_detail_api(
    sale_id: int,
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> SaleOut:
    """Obtiene una orden de venta específica."""
    try:
        return get_sale(db, sale_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{sale_id}/invoice", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def post_sale_invoice_api(
    sale_id: int,
    payload: InvoiceCreate,
    current_user: Usuario = Depends(require_roles("Admon", "Encargado", "Empleado")),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Emite la factura correspondiente a una venta existente."""
    try:
        return emit_invoice_for_sale(db, sale_id, payload, user_id=current_user.id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SaleConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post("/{sale_id}/cancel", response_model=SaleOut)
def post_sale_cancel_api(
    sale_id: int,
    current_user: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> SaleOut:
    """Anula una orden de venta (y su factura si aplica) devolviendo stock al almacén (Admon o Encargado)."""
    try:
        return cancel_sale(db, sale_id, user_id=current_user.id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SaleConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
