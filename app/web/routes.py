import html
import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user_web,
    get_current_user_web_allow_password_change,
    get_optional_user,
)
from app.models.inventory import Kardex, Usuario
from app.schemas.movement import MovementCreate, MovementUpdate
from app.schemas.product import ProductCreate, ProductUpdate
from app.schemas.report import ReportTab
from app.schemas.sale import (
    CustomerCreate,
    InvoiceCreate,
    SaleCreate,
    SaleItemCreate,
)
from app.schemas.user import UserCreate, UserUpdate
from app.services.email_service import send_reset_token_email
from app.services.inventory_service import (
    EntityNotFoundError,
    ProductHasMovementsError,
    ValidationBusinessError,
    _to_movement_out,
    create_movement,
    create_product,
    delete_movement,
    delete_product,
    get_dashboard_data,
    get_difference_report,
    list_almacenes,
    list_categorias,
    list_movements,
    list_products,
    list_unidades_medida,
    update_movement,
    update_product,
)
from app.services.password_reset_service import (
    activate_supabase_recovery_session,
    build_reset_url,
    change_user_password,
    consume_reset_token,
    create_reset_token_for_user,
    trigger_supabase_recovery_for_user,
    verify_active_token_for_user,
)
from app.services.sales_service import (
    SaleConflictError,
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
from app.services.user_service import (
    DuplicateEmailError,
    authenticate_user,
    create_user,
    delete_user,
    find_user_by_email_or_username,
    list_users,
    update_user,
)
from app.utils import format_currency, format_datetime, format_number

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.globals["format_number"] = format_number
templates.env.globals["format_currency"] = format_currency
templates.env.globals["format_datetime"] = format_datetime

router = APIRouter(include_in_schema=False)

MANAGER_ROLES = ("Admon", "Encargado")
OPERATOR_ROLES = ("Admon", "Encargado", "Empleado")
VALID_ROLES = ("Admon", "Encargado", "Empleado", "Lector")


def _parse_float(raw: str | None) -> float | None:
    """Convierte texto de formulario en float o None si está vacío."""
    if raw is None or not raw.strip():
        return None
    return float(raw)


def _parse_int(raw: str | None, default: int) -> int:
    """Convierte texto de formulario en int con valor por defecto."""
    if raw is None or not raw.strip():
        return default
    return int(float(raw))


def _parse_date(raw: str | None) -> date | None:
    """Convierte una fecha YYYY-MM-DD de formulario en date o None."""
    if raw is None or not raw.strip():
        return None
    return date.fromisoformat(raw.strip())


def _render_forbidden(request: Request, user: Usuario) -> HTMLResponse:
    """Renderiza página 403 cuando un usuario sin permisos accede a una vista restringida."""
    return templates.TemplateResponse(
        request=request,
        name="403.html",
        context={"current_user": user, "active_page": ""},
        status_code=status.HTTP_403_FORBIDDEN,
    )


def _build_report_context(
    db: Session,
    user: Usuario,
    tab: ReportTab,
    start_date_str: str | None,
    end_date_str: str | None,
    show_all: bool,
    error_message: str | None = None,
) -> dict[str, Any]:
    """Prepara el contexto compartido para la vista de reportes y sus parciales HTMX."""
    parsed_start = _parse_date(start_date_str)
    parsed_end = _parse_date(end_date_str)
    is_generated = show_all or (parsed_start is not None and parsed_end is not None)

    eff_start = None if show_all else parsed_start
    eff_end = None if show_all else parsed_end

    ingresos = (
        list_movements(db, movement_type="Ingreso", start_date=eff_start, end_date=eff_end)
        if is_generated
        else []
    )
    salidas = (
        list_movements(db, movement_type="Salida", start_date=eff_start, end_date=eff_end)
        if is_generated
        else []
    )
    differences = (
        get_difference_report(db, start_date=eff_start, end_date=eff_end, show_all=show_all)
        if is_generated and tab == "Diferencia"
        else []
    )

    active_movements = ingresos if tab == "Ingreso" else (salidas if tab == "Salida" else [])
    return {
        "current_user": user,
        "active_page": "reports",
        "active_tab": tab,
        "start_date": start_date_str or "",
        "end_date": end_date_str or "",
        "show_all": show_all,
        "is_generated": is_generated,
        "ingreso_count": len(ingresos),
        "salida_count": len(salidas),
        "movements": active_movements,
        "differences": differences,
        "error_message": error_message,
    }


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    msg: str | None = Query(default=None),
    current_user: Usuario | None = Depends(get_optional_user),
) -> Any:
    """Muestra la pantalla de inicio de sesión o redirige al inicio si ya hay sesión."""
    if current_user is not None:
        target = "/change-password" if current_user.must_change_password else "/"
        return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None, "email": "", "success_message": msg},
    )


def _issue_session_redirect(user: Usuario, target_url: str) -> RedirectResponse:
    """Emite cookie HttpOnly con JWT y redirige a la ruta indicada."""
    settings = get_settings()
    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    response = RedirectResponse(url=target_url, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        max_age=settings.access_token_expire_minutes * 60,
    )
    return response


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
) -> Any:
    """Procesa el login web, emite cookie HttpOnly con JWT y redirige al dashboard o cambio de clave."""
    user = authenticate_user(db, email, password)
    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": "Credenciales inválidas. Intente nuevamente.",
                "email": email,
                "success_message": None,
            },
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    target = "/change-password" if user.must_change_password else "/"
    return _issue_session_redirect(user, target)


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request) -> HTMLResponse:
    """Muestra la pantalla para solicitar un token temporal de recuperación."""
    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="forgot_password.html",
        context={
            "email": "",
            "error": None,
            "message": None,
            "email_sent": False,
            "email_status": None,
            "dev_token": None,
            "dev_reset_url": None,
            "step_enter_key": False,
            "expires_minutes": settings.reset_token_expire_minutes,
        },
    )


@router.post("/forgot-password", response_class=HTMLResponse)
def forgot_password_submit(
    request: Request,
    email: str = Form(...),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Genera un token temporal y lo envía por correo si la cuenta existe."""
    settings = get_settings()
    user = find_user_by_email_or_username(db, email)

    email_sent = False
    email_status: str | None = None
    dev_token: str | None = None
    dev_reset_url: str | None = None
    supabase_recovery_sent = False

    if settings.supabase_auth_enabled:
        supabase_recovery_sent = True
        if user is not None and user.activo and not user.bloqueado:
            base_url = (
                settings.public_base_url
                if settings.public_base_url != "http://127.0.0.1:8000"
                else str(request.base_url).rstrip("/")
            )
            email_sent, email_status = trigger_supabase_recovery_for_user(
                db,
                user,
                redirect_to=f"{base_url}/auth/supabase-recovery",
            )
        return templates.TemplateResponse(
            request=request,
            name="forgot_password.html",
            context={
                "email": email.strip(),
                "error": None,
                "message": (
                    "Si el correo está registrado, enviamos un enlace de recuperación a tu correo vía Supabase Auth."
                ),
                "email_sent": email_sent,
                "email_status": email_status,
                "dev_token": None,
                "dev_reset_url": None,
                "step_enter_key": False,
                "supabase_recovery_sent": supabase_recovery_sent,
                "expires_minutes": settings.reset_token_expire_minutes,
            },
        )

    if user is not None:
        raw_token, _record = create_reset_token_for_user(db, user)
        base_url = str(request.base_url).rstrip("/")
        reset_url = build_reset_url(user.email, raw_token, base_url=base_url)
        email_sent, email_status = send_reset_token_email(
            to_email=user.email,
            user_name=user.name,
            token=raw_token,
            reset_url=reset_url,
            expires_minutes=settings.reset_token_expire_minutes,
            generated_by_admin=False,
        )
        if settings.app_env == "development" and not settings.smtp_configured:
            dev_token = raw_token
            dev_reset_url = reset_url

    return templates.TemplateResponse(
        request=request,
        name="forgot_password.html",
        context={
            "email": email.strip(),
            "error": None,
            "message": (
                "Si el correo está registrado, enviamos una clave temporal con instrucciones "
                "para restablecer tu contraseña."
            ),
            "email_sent": email_sent,
            "email_status": email_status,
            "dev_token": dev_token,
            "dev_reset_url": dev_reset_url,
            "step_enter_key": True,
            "supabase_recovery_sent": False,
            "expires_minutes": settings.reset_token_expire_minutes,
        },
    )


@router.get("/auth/supabase-recovery", response_class=HTMLResponse)
def supabase_recovery_page(
    request: Request,
    token_hash: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Any:
    """Recibe el enlace de recuperación enviado por Supabase Auth y valida la sesión."""
    if token_hash:
        user = activate_supabase_recovery_session(db, token_hash=token_hash)
        if user is not None:
            return _issue_session_redirect(user, "/change-password")
        return templates.TemplateResponse(
            request=request,
            name="supabase_recovery.html",
            context={"error": "El enlace de recuperación es inválido o ha expirado."},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return templates.TemplateResponse(
        request=request,
        name="supabase_recovery.html",
        context={"error": None},
    )


@router.post("/auth/supabase-recovery")
def supabase_recovery_submit(
    request: Request,
    access_token: str = Form(...),
    db: Session = Depends(get_db),
) -> Any:
    """Valida el access_token de recuperación de Supabase Auth y redirige a /change-password."""
    user = activate_supabase_recovery_session(db, access_token=access_token)
    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="supabase_recovery.html",
            context={"error": "El enlace de recuperación es inválido, ya fue utilizado o expiró."},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return _issue_session_redirect(user, "/change-password")


@router.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(
    request: Request,
    email: str | None = Query(default=None),
    token: str | None = Query(default=None),
    copy: str | None = Query(default=None),
) -> HTMLResponse:
    """Muestra el formulario para ingresar con correo y token temporal."""
    return templates.TemplateResponse(
        request=request,
        name="reset_password.html",
        context={
            "email": email or "",
            "token": token or "",
            "auto_copy": bool(copy),
            "error": None,
        },
    )


@router.post("/reset-password")
def reset_password_submit(
    request: Request,
    email: str = Form(...),
    token: str = Form(...),
    db: Session = Depends(get_db),
) -> Any:
    """Valida el token temporal, inicia sesión y redirige obligatoriamente a cambiar contraseña."""
    user = consume_reset_token(db, email, token)
    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="reset_password.html",
            context={
                "email": email,
                "token": token,
                "error": "La clave temporal es inválida, ya fue utilizada o ha expirado.",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return _issue_session_redirect(user, "/change-password")


@router.get("/change-password", response_class=HTMLResponse)
def change_password_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web_allow_password_change),
) -> Any:
    """Vista dentro de la plataforma exclusiva para definir clave tras recuperación."""
    if not current_user.must_change_password:
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)

    return templates.TemplateResponse(
        request=request,
        name="change_password.html",
        context={
            "current_user": current_user,
            "active_page": "change_password",
            "error": None,
        },
    )


@router.post("/change-password")
def change_password_submit(
    request: Request,
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    current_user: Usuario = Depends(get_current_user_web_allow_password_change),
    db: Session = Depends(get_db),
) -> Any:
    """Actualiza la contraseña únicamente cuando proviene de recuperación y desbloquea la app."""
    if not current_user.must_change_password:
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)

    if new_password != confirm_password:
        return templates.TemplateResponse(
            request=request,
            name="change_password.html",
            context={
                "current_user": current_user,
                "active_page": "change_password",
                "error": "Las contraseñas nuevas no coinciden.",
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    try:
        change_user_password(
            db,
            current_user,
            new_password=new_password,
        )
    except ValidationBusinessError as exc:
        return templates.TemplateResponse(
            request=request,
            name="change_password.html",
            context={
                "current_user": current_user,
                "active_page": "change_password",
                "error": str(exc),
            },
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)


@router.post("/logout")
def logout_submit() -> RedirectResponse:
    """Cierra la sesión eliminando la cookie de autenticación."""
    settings = get_settings()
    response = RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    response.delete_cookie(key=settings.cookie_name)
    return response


@router.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista de bienvenida e inicio accesible para todos los usuarios autenticados."""
    summary = get_dashboard_data(db, include_value=False)
    low_stock_count = sum(1 for item in summary.product_stats if item.status == "Bajo")
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "current_user": current_user,
            "active_page": "home",
            "home_stats": {
                "total_products": summary.total_products,
                "total_movements": summary.total_ingresos + summary.total_salidas,
                "low_stock_count": low_stock_count,
            },
        },
    )


@router.get("/catalog", response_class=HTMLResponse)
def catalog_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista del Catálogo y Reglas de Stock."""
    return templates.TemplateResponse(
        request=request,
        name="catalog.html",
        context={
            "current_user": current_user,
            "active_page": "catalog",
            "products": list_products(db),
            "categorias": list_categorias(db),
            "unidades_medida": list_unidades_medida(db),
            "error_message": None,
        },
    )


@router.post("/catalog/products", response_class=HTMLResponse)
def catalog_create_product(
    request: Request,
    sku: str = Form(...),
    nombre: str = Form(...),
    categoria_id: str | None = Form(default=None),
    unidad_medida_id: str | None = Form(default=None),
    alto: str | None = Form(default=None),
    ancho: str | None = Form(default=None),
    costo_unitario: str | None = Form(default="0"),
    precio_venta: str | None = Form(default="0"),
    stock_minimo: str | None = Form(default="5"),
    stock_maximo: str | None = Form(default="100"),
    descripcion: str | None = Form(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Crea un producto vía HTMX (Admon o Encargado) y retorna la tabla actualizada."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        payload = ProductCreate(
            sku=sku,
            nombre=nombre,
            categoria_id=_parse_int(categoria_id, 0) or None,
            unidad_medida_id=_parse_int(unidad_medida_id, 0) or None,
            alto=_parse_float(alto),
            ancho=_parse_float(ancho),
            costo_unitario=_parse_float(costo_unitario) or 0.0,
            precio_venta=_parse_float(precio_venta) or 0.0,
            stock_minimo=_parse_float(stock_minimo) if stock_minimo and stock_minimo.strip() else 5.0,
            stock_maximo=_parse_float(stock_maximo),
            descripcion=descripcion,
        )
        create_product(db, payload)
    except (ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/catalog_table.html",
        context={
            "current_user": current_user,
            "products": list_products(db),
            "error_message": error_msg,
        },
    )


@router.post("/catalog/products/{product_id}/edit", response_class=HTMLResponse)
def catalog_edit_product(
    request: Request,
    product_id: int,
    sku: str = Form(...),
    nombre: str = Form(...),
    categoria_id: str | None = Form(default=None),
    unidad_medida_id: str | None = Form(default=None),
    alto: str | None = Form(default=None),
    ancho: str | None = Form(default=None),
    costo_unitario: str | None = Form(default="0"),
    precio_venta: str | None = Form(default="0"),
    stock_minimo: str | None = Form(default="5"),
    stock_maximo: str | None = Form(default="100"),
    descripcion: str | None = Form(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Actualiza un producto vía HTMX (Admon o Encargado) y retorna la tabla actualizada."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        payload = ProductUpdate(
            sku=sku,
            nombre=nombre,
            categoria_id=_parse_int(categoria_id, 0) or None,
            unidad_medida_id=_parse_int(unidad_medida_id, 0) or None,
            alto=_parse_float(alto),
            ancho=_parse_float(ancho),
            costo_unitario=_parse_float(costo_unitario) or 0.0,
            precio_venta=_parse_float(precio_venta) or 0.0,
            stock_minimo=_parse_float(stock_minimo) if stock_minimo and stock_minimo.strip() else 5.0,
            stock_maximo=_parse_float(stock_maximo),
            descripcion=descripcion,
        )
        update_product(db, product_id, payload)
    except (EntityNotFoundError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/catalog_table.html",
        context={
            "current_user": current_user,
            "products": list_products(db),
            "error_message": error_msg,
        },
    )


@router.delete("/catalog/products/{product_id}", response_class=HTMLResponse)
def catalog_delete_product(
    request: Request,
    product_id: int,
    force: bool = Query(default=True),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Elimina un producto vía HTMX (Admon o Encargado) y retorna la tabla actualizada."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        delete_product(db, product_id, force=force)
    except (EntityNotFoundError, ProductHasMovementsError, ValidationBusinessError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/catalog_table.html",
        context={
            "current_user": current_user,
            "products": list_products(db),
            "error_message": error_msg,
        },
    )


@router.get("/movements", response_class=HTMLResponse)
def movements_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista de Gestión de Movimientos (Ingresos y Salidas en Kardex)."""
    return templates.TemplateResponse(
        request=request,
        name="movements.html",
        context={
            "current_user": current_user,
            "active_page": "movements",
            "products": list_products(db),
            "almacenes": list_almacenes(db),
            "movements": list_movements(db, limit=10),
            "error_message": None,
        },
    )


@router.post("/movements", response_class=HTMLResponse)
def movements_create(
    request: Request,
    type: str = Form(...),
    product_id: int = Form(...),
    quantity: str | None = Form(default=None),
    alto: str | None = Form(default=None),
    ancho: str | None = Form(default=None),
    piezas: str | None = Form(default="1"),
    almacen_id: str | None = Form(default=None),
    warehouse: str | None = Form(default=None),
    notes: str | None = Form(default=None),
    cost: str | None = Form(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Registra un movimiento en Kardex vía HTMX (Admon, Encargado o Empleado)."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        parsed_qty = _parse_float(quantity)
        payload = MovementCreate(
            type="Ingreso" if type == "Ingreso" else "Salida",
            product_id=product_id,
            quantity=parsed_qty if (parsed_qty is not None and parsed_qty > 0) else None,
            alto=_parse_float(alto),
            ancho=_parse_float(ancho),
            piezas=_parse_float(piezas) or 1.0,
            almacen_id=_parse_int(almacen_id, 0) or None,
            warehouse=warehouse,
            notes=notes,
            cost=_parse_float(cost) if type == "Ingreso" else None,
        )
        create_movement(db, payload, user_id=current_user.id)
    except (EntityNotFoundError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/movements_recent.html",
        context={
            "current_user": current_user,
            "movements": list_movements(db, limit=10),
            "error_message": error_msg,
        },
    )


@router.get("/sales", response_class=HTMLResponse)
def sales_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista del módulo de Órdenes de Venta."""
    return templates.TemplateResponse(
        request=request,
        name="sales.html",
        context={
            "current_user": current_user,
            "active_page": "sales",
            "sales": list_sales(db),
            "customers": list_customers(db),
            "products": list_products(db),
            "almacenes": list_almacenes(db),
            "pending_exits": list_pending_exits(db),
            "selected_customer_id": None,
            "error_message": None,
            "success_message": None,
        },
    )


@router.get("/sales/pending-exits", response_class=HTMLResponse)
def sales_pending_exits_partial(
    request: Request,
    _current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Parcial HTMX con salidas disponibles para vincular a una venta."""
    return templates.TemplateResponse(
        request=request,
        name="partials/sales_pending_exits_picker.html",
        context={"pending_exits": list_pending_exits(db)},
    )


@router.get("/sales/invoices", response_class=HTMLResponse)
def sales_invoices_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista dedicada del módulo de Facturas Emitidas."""
    return templates.TemplateResponse(
        request=request,
        name="invoices.html",
        context={
            "current_user": current_user,
            "active_page": "invoices",
            "invoices": list_invoices(db),
            "error_message": None,
            "success_message": None,
        },
    )


@router.get("/sales/invoices/table", response_class=HTMLResponse)
def sales_invoices_table_partial(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Parcial HTMX con la tabla actualizada de facturas."""
    return templates.TemplateResponse(
        request=request,
        name="partials/invoices_table.html",
        context={
            "current_user": current_user,
            "invoices": list_invoices(db),
            "error_message": None,
            "success_message": None,
        },
    )


@router.get("/sales/table", response_class=HTMLResponse)
def sales_table_partial(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Parcial HTMX con la tabla actualizada de ventas y facturas."""
    return templates.TemplateResponse(
        request=request,
        name="partials/sales_table.html",
        context={
            "current_user": current_user,
            "sales": list_sales(db),
            "error_message": None,
            "success_message": None,
        },
    )


@router.post("/sales/customers", response_class=HTMLResponse)
def sales_create_customer(
    request: Request,
    tipo_persona: str = Form(default="NATURAL"),
    tipo_documento: str = Form(default="NIT"),
    numero_documento: str = Form(...),
    nombres: str | None = Form(default=None),
    apellidos: str | None = Form(default=None),
    razon_social: str | None = Form(default=None),
    telefono: str | None = Form(default=None),
    email: str | None = Form(default=None),
    direccion: str | None = Form(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Crea un cliente vía HTMX y retorna el selector actualizado."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    selected_id: int | None = None
    customer_error: str | None = None
    customer_success: str | None = None
    try:
        created = create_customer(
            db,
            CustomerCreate(
                tipo_persona="JURIDICA" if tipo_persona == "JURIDICA" else "NATURAL",
                tipo_documento=tipo_documento,
                numero_documento=numero_documento,
                nombres=nombres,
                apellidos=apellidos,
                razon_social=razon_social,
                telefono=telefono,
                email=email,
                direccion=direccion,
            ),
        )
        selected_id = created.id
        customer_success = f"Cliente '{created.nombre_completo}' agregado."
    except (ValidationBusinessError, ValueError) as exc:
        customer_error = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/sales_customer_options.html",
        context={
            "customers": list_customers(db),
            "selected_customer_id": selected_id,
            "customer_error": customer_error,
            "customer_success": customer_success,
        },
    )


@router.post("/sales", response_class=HTMLResponse)
def sales_create_order(
    request: Request,
    cliente_id: str | None = Form(default=None),
    almacen_id: str | None = Form(default=None),
    observaciones: str | None = Form(default=None),
    emitir_factura: str | None = Form(default=None),
    serie: str = Form(default="A"),
    metodo_pago: str = Form(default="EFECTIVO"),
    fecha_vencimiento: str | None = Form(default=None),
    marcar_pagada: str | None = Form(default=None),
    items_json: str = Form(default="[]"),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Registra una orden de venta vía HTMX con emisión opcional de factura."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    success_msg: str | None = None
    try:
        raw_items = json.loads(items_json)
        if not isinstance(raw_items, list) or not raw_items:
            raise ValueError("Debes incluir al menos un producto en la venta.")

        items = [SaleItemCreate(**entry) for entry in raw_items]
        emit_flag = str(emitir_factura or "").lower() in {"true", "1", "on", "si", "sí"}
        paid_flag = str(marcar_pagada or "").lower() in {"true", "1", "on", "si", "sí"}
        sale = create_sale(
            db,
            SaleCreate(
                cliente_id=_parse_int(cliente_id, 0) or None,
                almacen_id=_parse_int(almacen_id, 0) or None,
                items=items,
                observaciones=observaciones,
                emitir_factura=emit_flag,
                serie=serie,
                metodo_pago=metodo_pago,  # type: ignore[arg-type]
                fecha_vencimiento=_parse_date(fecha_vencimiento),
                marcar_pagada=paid_flag,
            ),
            user_id=current_user.id,
        )
        if sale.factura:
            success_msg = (
                f"Venta {sale.numero_orden} registrada y facturada "
                f"({sale.factura.serie}-{sale.factura.numero_factura})."
            )
        else:
            success_msg = f"Venta {sale.numero_orden} registrada correctamente (pendiente de facturar)."
    except (
        EntityNotFoundError,
        ValidationBusinessError,
        SaleConflictError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/sales_table.html",
        context={
            "current_user": current_user,
            "sales": list_sales(db),
            "error_message": error_msg,
            "success_message": success_msg,
        },
    )


@router.get("/sales/invoices/{invoice_id}", response_class=HTMLResponse)
def sales_invoice_detail_modal(
    request: Request,
    invoice_id: int,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Abre el modal de detalle de factura emitida."""
    try:
        invoice = get_invoice(db, invoice_id)
    except EntityNotFoundError as exc:
        return HTMLResponse(
            f'<div class="p-4 text-sm text-red-600">{html.escape(str(exc))}</div>',
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return templates.TemplateResponse(
        request=request,
        name="partials/invoice_detail_modal.html",
        context={"current_user": current_user, "invoice": invoice},
    )


@router.post("/sales/invoices/{invoice_id}/pay", response_class=HTMLResponse)
def sales_invoice_mark_paid_web(
    request: Request,
    invoice_id: int,
    from_table: int = Query(default=0),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Marca una factura como pagada desde el modal o desde la tabla de facturas."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    success_msg: str | None = None
    try:
        invoice = mark_invoice_paid(db, invoice_id)
        success_msg = f"Factura {invoice.serie}-{invoice.numero_factura} marcada como pagada."
    except (EntityNotFoundError, SaleConflictError) as exc:
        error_msg = str(exc)
        if not from_table:
            return HTMLResponse(
                f'<div class="p-4 text-sm text-red-600">{html.escape(str(exc))}</div>',
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    if from_table:
        return templates.TemplateResponse(
            request=request,
            name="partials/invoices_table.html",
            context={
                "current_user": current_user,
                "invoices": list_invoices(db),
                "error_message": error_msg,
                "success_message": success_msg,
            },
        )
    return templates.TemplateResponse(
        request=request,
        name="partials/invoice_detail_modal.html",
        context={"current_user": current_user, "invoice": invoice},
    )


@router.get("/sales/{sale_id}/invoice-modal", response_class=HTMLResponse)
def sales_emit_invoice_modal(
    request: Request,
    sale_id: int,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Abre el modal para facturar una orden de venta existente."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    try:
        sale = get_sale(db, sale_id)
    except EntityNotFoundError as exc:
        return HTMLResponse(
            f'<div class="p-4 text-sm text-red-600">{html.escape(str(exc))}</div>',
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return templates.TemplateResponse(
        request=request,
        name="partials/sale_invoice_modal.html",
        context={"current_user": current_user, "sale": sale},
    )


@router.post("/sales/{sale_id}/invoice", response_class=HTMLResponse)
def sales_emit_invoice_submit(
    request: Request,
    sale_id: int,
    serie: str = Form(default="A"),
    metodo_pago: str = Form(default="EFECTIVO"),
    fecha_vencimiento: str | None = Form(default=None),
    observaciones: str | None = Form(default=None),
    marcar_pagada: str | None = Form(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Emite factura para una venta existente vía HTMX y refresca la tabla."""
    if current_user.role not in OPERATOR_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    success_msg: str | None = None
    try:
        paid_flag = str(marcar_pagada or "").lower() in {"true", "1", "on", "si", "sí"}
        invoice = emit_invoice_for_sale(
            db,
            sale_id,
            InvoiceCreate(
                serie=serie,
                metodo_pago=metodo_pago,  # type: ignore[arg-type]
                fecha_vencimiento=_parse_date(fecha_vencimiento),
                observaciones=observaciones,
                marcar_pagada=paid_flag,
            ),
            user_id=current_user.id,
        )
        success_msg = f"Factura {invoice.serie}-{invoice.numero_factura} emitida correctamente."
    except (EntityNotFoundError, SaleConflictError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/sales_table.html",
        context={
            "current_user": current_user,
            "sales": list_sales(db),
            "error_message": error_msg,
            "success_message": success_msg,
        },
    )


@router.post("/sales/{sale_id}/cancel", response_class=HTMLResponse)
def sales_cancel_order_web(
    request: Request,
    sale_id: int,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Anula una orden de venta y devuelve el stock al almacén (Admon o Encargado)."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    success_msg: str | None = None
    try:
        sale = cancel_sale(db, sale_id, user_id=current_user.id)
        success_msg = f"Venta {sale.numero_orden} anulada y stock restaurado."
    except (EntityNotFoundError, SaleConflictError, ValidationBusinessError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/sales_table.html",
        context={
            "current_user": current_user,
            "sales": list_sales(db),
            "error_message": error_msg,
            "success_message": success_msg,
        },
    )


@router.get("/search", response_class=HTMLResponse)
def search_page(
    request: Request,
    search: str | None = Query(default=None),
    movement_type: str = Query(default="Todos"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista de Búsqueda e Historial Unificado de Movimientos."""
    movements = list_movements(
        db,
        search=search,
        movement_type=movement_type,
        start_date=_parse_date(start_date),
        end_date=_parse_date(end_date),
    )
    return templates.TemplateResponse(
        request=request,
        name="history.html",
        context={
            "current_user": current_user,
            "active_page": "search",
            "movements": movements,
            "search": search or "",
            "filter_type": movement_type,
            "start_date": start_date or "",
            "end_date": end_date or "",
        },
    )


@router.get("/search/table", response_class=HTMLResponse)
def search_table_partial(
    request: Request,
    search: str | None = Query(default=None),
    movement_type: str = Query(default="Todos"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    _current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Parcial HTMX con la tabla filtrada de historial."""
    movements = list_movements(
        db,
        search=search,
        movement_type=movement_type,
        start_date=_parse_date(start_date),
        end_date=_parse_date(end_date),
    )
    return templates.TemplateResponse(
        request=request,
        name="partials/history_table.html",
        context={"movements": movements},
    )


@router.get("/reports", response_class=HTMLResponse)
def reports_page(
    request: Request,
    tab: ReportTab = Query(default="Ingreso"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    show_all: bool = Query(default=False),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista del Generador de Reportes (Admon o Encargado)."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    ctx = _build_report_context(db, current_user, tab, start_date, end_date, show_all)
    return templates.TemplateResponse(request=request, name="reports.html", context=ctx)


@router.get("/reports/results", response_class=HTMLResponse)
def reports_results_partial(
    request: Request,
    tab: ReportTab = Query(default="Ingreso"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    show_all: bool = Query(default=False),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Parcial HTMX con resultados de reportes por pestaña."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    ctx = _build_report_context(db, current_user, tab, start_date, end_date, show_all)
    return templates.TemplateResponse(
        request=request,
        name="partials/reports_results.html",
        context=ctx,
    )


@router.get("/reports/movements/{movement_id}/edit", response_class=HTMLResponse)
def reports_edit_movement_modal(
    request: Request,
    movement_id: int,
    tab: ReportTab = Query(default="Ingreso"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    show_all: bool = Query(default=False),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Retorna el modal HTMX para editar un movimiento desde Reportes (Admon o Encargado)."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    kardex = db.get(Kardex, movement_id)
    if kardex is None:
        return HTMLResponse("", status_code=status.HTTP_404_NOT_FOUND)

    return templates.TemplateResponse(
        request=request,
        name="partials/movement_edit_modal.html",
        context={
            "movement": _to_movement_out(kardex),
            "almacenes": list_almacenes(db),
            "active_tab": tab,
            "start_date": start_date or "",
            "end_date": end_date or "",
            "show_all": show_all,
        },
    )


@router.post("/reports/movements/{movement_id}", response_class=HTMLResponse)
def reports_update_movement(
    request: Request,
    movement_id: int,
    quantity: str = Form(...),
    alto: str | None = Form(default=None),
    ancho: str | None = Form(default=None),
    almacen_id: str | None = Form(default=None),
    warehouse: str | None = Form(default=None),
    notes: str | None = Form(default=None),
    tab: ReportTab = Form(default="Ingreso"),
    start_date: str | None = Form(default=None),
    end_date: str | None = Form(default=None),
    show_all: bool = Form(default=False),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Actualiza un movimiento desde Reportes y refresca la tabla."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        update_movement(
            db,
            movement_id,
            MovementUpdate(
                quantity=_parse_float(quantity) or 0.0,
                alto=_parse_float(alto),
                ancho=_parse_float(ancho),
                almacen_id=_parse_int(almacen_id, 0) or None,
                warehouse=warehouse,
                notes=notes,
            ),
        )
    except (EntityNotFoundError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    ctx = _build_report_context(
        db, current_user, tab, start_date, end_date, show_all, error_message=error_msg
    )
    return templates.TemplateResponse(
        request=request,
        name="partials/reports_results.html",
        context=ctx,
    )


@router.delete("/reports/movements/{movement_id}", response_class=HTMLResponse)
def reports_delete_movement(
    request: Request,
    movement_id: int,
    tab: ReportTab = Query(default="Ingreso"),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    show_all: bool = Query(default=False),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Elimina un movimiento desde Reportes y refresca la tabla."""
    if current_user.role not in MANAGER_ROLES:
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        delete_movement(db, movement_id)
    except (EntityNotFoundError, ValidationBusinessError) as exc:
        error_msg = str(exc)

    ctx = _build_report_context(
        db, current_user, tab, start_date, end_date, show_all, error_message=error_msg
    )
    return templates.TemplateResponse(
        request=request,
        name="partials/reports_results.html",
        context=ctx,
    )


@router.get("/admin", response_class=HTMLResponse)
def admin_page(
    request: Request,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Vista de Administración de Usuarios (solo Admon)."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "current_user": current_user,
            "active_page": "admin",
            "users": list_users(db),
            "error_message": None,
        },
    )


@router.post("/admin/users", response_class=HTMLResponse)
def admin_create_user(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    role: str = Form(default="Empleado"),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Crea un usuario vía HTMX (solo Admon) sin asignar contraseña directa."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        valid_role = role if role in VALID_ROLES else "Empleado"
        create_user(
            db,
            UserCreate(
                name=name,
                email=email,
                role=valid_role,  # type: ignore[arg-type]
            ),
        )
    except (DuplicateEmailError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/admin_users_table.html",
        context={
            "current_user": current_user,
            "users": list_users(db),
            "error_message": error_msg,
        },
    )


@router.post("/admin/users/{user_id}/edit", response_class=HTMLResponse)
def admin_update_user(
    request: Request,
    user_id: int,
    name: str = Form(...),
    email: str = Form(...),
    role: str = Form(default="Empleado"),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Actualiza datos y rol de un usuario vía HTMX (solo Admon)."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        valid_role = role if role in VALID_ROLES else "Empleado"
        update_user(
            db,
            user_id,
            UserUpdate(
                name=name,
                email=email,
                role=valid_role,  # type: ignore[arg-type]
            ),
        )
    except (EntityNotFoundError, DuplicateEmailError, ValidationBusinessError, ValueError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/admin_users_table.html",
        context={
            "current_user": current_user,
            "users": list_users(db),
            "error_message": error_msg,
        },
    )


@router.delete("/admin/users/{user_id}", response_class=HTMLResponse)
def admin_delete_user(
    request: Request,
    user_id: int,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Elimina un usuario vía HTMX (solo Admon) y actualiza la tabla."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    error_msg: str | None = None
    try:
        delete_user(db, user_id, current_user_id=current_user.id)
    except (EntityNotFoundError, ValidationBusinessError) as exc:
        error_msg = str(exc)

    return templates.TemplateResponse(
        request=request,
        name="partials/admin_users_table.html",
        context={
            "current_user": current_user,
            "users": list_users(db),
            "error_message": error_msg,
        },
    )


@router.post("/admin/users/{user_id}/reset-token", response_class=HTMLResponse)
def admin_generate_user_reset_token(
    request: Request,
    user_id: int,
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Genera una clave temporal para un usuario y abre el modal de gestión (solo Admon)."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    target_user = db.get(Usuario, user_id)
    if target_user is None:
        return HTMLResponse(
            '<div class="p-4 text-sm text-red-600">Usuario no encontrado.</div>',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    settings = get_settings()
    raw_token, _record = create_reset_token_for_user(
        db,
        target_user,
        created_by_id=current_user.id,
    )
    base_url = str(request.base_url).rstrip("/")
    reset_url = build_reset_url(target_user.email, raw_token, base_url=base_url)

    return templates.TemplateResponse(
        request=request,
        name="partials/admin_reset_token_modal.html",
        context={
            "target_user": target_user,
            "token": raw_token,
            "reset_url": reset_url,
            "expires_minutes": settings.reset_token_expire_minutes,
        },
    )


@router.post("/admin/users/{user_id}/send-reset-email", response_class=HTMLResponse)
def admin_send_user_reset_email(
    request: Request,
    user_id: int,
    token: str = Form(...),
    reset_url: str = Form(...),
    current_user: Usuario = Depends(get_current_user_web),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Envía por correo la clave temporal generada previamente por el administrador."""
    if current_user.role != "Admon":
        return _render_forbidden(request, current_user)

    target_user = db.get(Usuario, user_id)
    if target_user is None:
        return HTMLResponse(
            '<div class="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">Usuario no encontrado.</div>',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    active_record = verify_active_token_for_user(db, target_user.id, token)
    if active_record is None:
        return HTMLResponse(
            '<div class="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">Esta clave ya expiró o fue invalidada. Genera una nueva.</div>',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    settings = get_settings()
    if settings.supabase_auth_enabled and not settings.smtp_configured:
        base_url = (
            settings.public_base_url
            if settings.public_base_url != "http://127.0.0.1:8000"
            else str(request.base_url).rstrip("/")
        )
        email_sent, email_message = trigger_supabase_recovery_for_user(
            db,
            target_user,
            redirect_to=f"{base_url}/auth/supabase-recovery",
        )
    else:
        email_sent, email_message = send_reset_token_email(
            to_email=target_user.email,
            user_name=target_user.name,
            token=token,
            reset_url=reset_url,
            expires_minutes=settings.reset_token_expire_minutes,
            generated_by_admin=True,
        )

    safe_msg = html.escape(email_message)
    if email_sent:
        return HTMLResponse(
            f'<div class="p-3 rounded-lg bg-green-50 border border-green-200 text-green-800 text-xs">{safe_msg}</div>'
        )
    return HTMLResponse(
        f'<div class="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs">{safe_msg} Puedes copiar la clave o el enlace arriba y compartirlo manualmente.</div>'
    )
