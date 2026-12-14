from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.models.inventory import Usuario
from app.schemas.movement import MovementOut
from app.schemas.report import DifferenceItem, ReportResponse, ReportTab
from app.services.export_service import generate_report_excel, generate_report_pdf
from app.services.inventory_service import get_difference_report, list_movements

router = APIRouter(prefix="/reports", tags=["Reportes"])


def _build_report_payload(
    db: Session,
    tab: ReportTab,
    start_date: date | None,
    end_date: date | None,
    show_all: bool,
) -> tuple[str, list[MovementOut], list[DifferenceItem]]:
    """Prepara la etiqueta de fechas y los datos filtrados para un reporte."""
    if not show_all and (not start_date or not end_date):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debe indicar start_date y end_date o establecer show_all=true.",
        )

    date_label = "Histórico Completo" if show_all else f"Del {start_date} al {end_date}"
    if tab == "Diferencia":
        diffs = get_difference_report(
            db,
            start_date=start_date,
            end_date=end_date,
            show_all=show_all,
        )
        return date_label, [], diffs

    movs = list_movements(
        db,
        movement_type=tab,
        start_date=None if show_all else start_date,
        end_date=None if show_all else end_date,
    )
    return date_label, movs, []


def _build_full_report_payload(
    db: Session,
    start_date: date | None,
    end_date: date | None,
    show_all: bool,
) -> tuple[str, list[MovementOut], list[MovementOut], list[DifferenceItem]]:
    """Prepara la etiqueta de fechas y los datos completos (Ingresos, Salidas y Diferencias)."""
    if not show_all and (not start_date or not end_date):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debe indicar start_date y end_date o establecer show_all=true.",
        )

    date_label = "Histórico Completo" if show_all else f"Del {start_date} al {end_date}"
    eff_start = None if show_all else start_date
    eff_end = None if show_all else end_date

    ingresos = list_movements(
        db,
        movement_type="Ingreso",
        start_date=eff_start,
        end_date=eff_end,
    )
    salidas = list_movements(
        db,
        movement_type="Salida",
        start_date=eff_start,
        end_date=eff_end,
    )
    differences = get_difference_report(
        db,
        start_date=start_date,
        end_date=end_date,
        show_all=show_all,
    )
    return date_label, ingresos, salidas, differences


@router.get("", response_model=ReportResponse)
def get_report(
    tab: ReportTab = Query(default="Ingreso"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    show_all: bool = Query(default=False),
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> ReportResponse:
    """Genera los datos de reporte de ingresos, salidas o diferencia de áreas (Admon o Encargado)."""
    date_label, movs, diffs = _build_report_payload(db, tab, start_date, end_date, show_all)
    return ReportResponse(
        tab=tab,
        date_range_label=date_label,
        movements=movs,
        differences=diffs,
    )


@router.get("/export/pdf")
def export_report_pdf(
    tab: ReportTab | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    show_all: bool = Query(default=False),
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> Response:
    """Descarga el reporte completo en formato PDF (Totales, Ingresos, Salidas y Diferencias)."""
    del tab
    date_label, ingresos, salidas, differences = _build_full_report_payload(
        db, start_date, end_date, show_all
    )
    pdf_bytes = generate_report_pdf(ingresos, salidas, differences, date_label)
    suffix = "todos" if show_all else f"{start_date}_al_{end_date}"
    filename = f"reporte-completo-{suffix}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/excel")
def export_report_excel(
    tab: ReportTab | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    show_all: bool = Query(default=False),
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> Response:
    """Descarga el reporte completo en Excel (.xlsx) con hojas Ingresos, Salidas, Diferencia y Totales."""
    del tab
    date_label, ingresos, salidas, differences = _build_full_report_payload(
        db, start_date, end_date, show_all
    )
    xlsx_bytes = generate_report_excel(ingresos, salidas, differences, date_label)
    suffix = "todos" if show_all else f"{start_date}_al_{end_date}"
    filename = f"reporte-completo-{suffix}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
