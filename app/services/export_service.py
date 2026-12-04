from datetime import datetime, timezone
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.movement import MovementOut
from app.schemas.report import DifferenceItem
from app.utils import format_currency, format_datetime, format_number

_SECTION_COLORS: dict[str, str] = {
    "Totales": "#001f3f",
    "Ingresos": "#16a34a",
    "Salidas": "#dc2626",
    "Diferencia": "#4f46e5",
}

_CURRENCY_FMT = '"Q"#,##0.00'
_INT_FMT = "#,##0"
_NUM_FMT = "#,##0.##"
_AREA_FMT = "#,##0.00"


def _format_measures(mov: MovementOut) -> str:
    """Formatea alto y ancho de un movimiento cuando existen medidas."""
    if mov.height and mov.width:
        return f"{format_number(mov.height)}m x {format_number(mov.width)}m"
    return "-"


def _compute_report_totals(
    ingresos: list[MovementOut],
    salidas: list[MovementOut],
    differences: list[DifferenceItem],
) -> dict[str, Any]:
    """Calcula métricas globales y desglose por almacén para los reportes completos."""
    ingreso_qty = sum(float(m.quantity) for m in ingresos)
    ingreso_cost = sum(float(m.cost or 0.0) * float(m.quantity) for m in ingresos)
    salida_qty = sum(float(m.quantity) for m in salidas)

    area_in = sum(float(d.area_in) for d in differences)
    area_out = sum(float(d.area_out) for d in differences)
    area_diff = sum(float(d.area_diff) for d in differences)

    warehouse_map: dict[str, dict[str, Any]] = {}
    for mov in ingresos:
        wh = mov.warehouse or "Sin almacén"
        bucket = warehouse_map.setdefault(
            wh,
            {
                "warehouse": wh,
                "ingreso_count": 0,
                "ingreso_qty": 0.0,
                "ingreso_cost": 0.0,
                "salida_count": 0,
                "salida_qty": 0.0,
                "net_qty": 0.0,
            },
        )
        bucket["ingreso_count"] += 1
        bucket["ingreso_qty"] += float(mov.quantity)
        bucket["ingreso_cost"] += float(mov.cost or 0.0) * float(mov.quantity)

    for mov in salidas:
        wh = mov.warehouse or "Sin almacén"
        bucket = warehouse_map.setdefault(
            wh,
            {
                "warehouse": wh,
                "ingreso_count": 0,
                "ingreso_qty": 0.0,
                "ingreso_cost": 0.0,
                "salida_count": 0,
                "salida_qty": 0.0,
                "net_qty": 0.0,
            },
        )
        bucket["salida_count"] += 1
        bucket["salida_qty"] += float(mov.quantity)

    by_warehouse: list[dict[str, Any]] = []
    for wh_name in sorted(warehouse_map):
        bucket = warehouse_map[wh_name]
        bucket["net_qty"] = bucket["ingreso_qty"] - bucket["salida_qty"]
        by_warehouse.append(bucket)

    return {
        "ingreso_count": len(ingresos),
        "ingreso_qty": ingreso_qty,
        "ingreso_cost": ingreso_cost,
        "salida_count": len(salidas),
        "salida_qty": salida_qty,
        "net_qty": ingreso_qty - salida_qty,
        "products_count": len(differences),
        "area_in": area_in,
        "area_out": area_out,
        "area_diff": area_diff,
        "by_warehouse": by_warehouse,
    }


def _style_header_row(ws: Any, row_idx: int, hex_color: str, col_count: int) -> None:
    """Aplica color, negrita y centrado a una fila de encabezados en openpyxl."""
    clean_hex = hex_color.lstrip("#")
    fill = PatternFill(start_color=clean_hex, end_color=clean_hex, fill_type="solid")
    font = Font(bold=True, color="FFFFFF")
    align = Alignment(horizontal="center", vertical="center")
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = fill
        cell.font = font
        cell.alignment = align


def _style_total_row(
    ws: Any,
    row_idx: int,
    col_count: int,
    fill_hex: str = "E2E8F0",
    border_hex: str = "64748B",
) -> None:
    """Resalta una fila de totales con negrita, fondo suave y borde superior."""
    fill = PatternFill(start_color=fill_hex, end_color=fill_hex, fill_type="solid")
    font = Font(bold=True, color="0F172A")
    top_side = Side(style="medium", color=border_hex)
    bottom_side = Side(style="thin", color=border_hex)
    border = Border(top=top_side, bottom=bottom_side)
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = fill
        cell.font = font
        cell.border = border


def _autofit_worksheet(ws: Any, min_width: int = 12, max_width: int = 44) -> None:
    """Ajusta anchos de columna evitando errores con celdas combinadas."""
    for col_idx in range(1, ws.max_column + 1):
        max_len = min_width
        for row_idx in range(1, ws.max_row + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell, MergedCell):
                continue
            val = cell.value
            if val is None:
                continue
            text = str(val)
            # No expandir por fórmulas largas; estimar ancho legible
            if text.startswith("="):
                max_len = max(max_len, 14)
            else:
                max_len = max(max_len, len(text))
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = min(max_len + 4, max_width)


def _populate_ingresos_sheet(ws: Any, ingresos: list[MovementOut]) -> int:
    """Llena la hoja Ingresos con fórmulas de costo total y fila TOTAL."""
    ws.title = "Ingresos"
    headers = [
        "Fecha",
        "Producto",
        "Medidas",
        "Cantidad",
        "Costo Unit. (Q)",
        "Total (Q)",
        "Almacén",
        "Notas",
    ]
    ws.append(headers)
    _style_header_row(ws, 1, _SECTION_COLORS["Ingresos"], len(headers))

    for idx, mov in enumerate(ingresos, start=2):
        ws.append(
            [
                format_datetime(mov.date),
                mov.product_name,
                _format_measures(mov),
                float(mov.quantity),
                float(mov.cost or 0.0),
                f"=D{idx}*E{idx}",
                mov.warehouse,
                mov.notes or "",
            ]
        )
        ws.cell(row=idx, column=4).number_format = _NUM_FMT
        ws.cell(row=idx, column=5).number_format = _CURRENCY_FMT
        ws.cell(row=idx, column=6).number_format = _CURRENCY_FMT

    ing_end = 1 + len(ingresos)
    if ingresos:
        total_row = ing_end + 1
        ws.append(["TOTAL", "", "", f"=SUM(D2:D{ing_end})", "", f"=SUM(F2:F{ing_end})", "", ""])
        _style_total_row(ws, total_row, len(headers), fill_hex="DCFCE7", border_hex="16A34A")
        ws.cell(row=total_row, column=4).number_format = _NUM_FMT
        ws.cell(row=total_row, column=6).number_format = _CURRENCY_FMT

    _autofit_worksheet(ws)
    return ing_end


def _populate_salidas_sheet(ws: Any, salidas: list[MovementOut]) -> int:
    """Llena la hoja Salidas con fila TOTAL."""
    ws.title = "Salidas"
    headers = ["Fecha", "Producto", "Medidas", "Cantidad", "Almacén", "Notas"]
    ws.append(headers)
    _style_header_row(ws, 1, _SECTION_COLORS["Salidas"], len(headers))

    for idx, mov in enumerate(salidas, start=2):
        ws.append(
            [
                format_datetime(mov.date),
                mov.product_name,
                _format_measures(mov),
                float(mov.quantity),
                mov.warehouse,
                mov.notes or "",
            ]
        )
        ws.cell(row=idx, column=4).number_format = _NUM_FMT

    sal_end = 1 + len(salidas)
    if salidas:
        total_row = sal_end + 1
        ws.append(["TOTAL", "", "", f"=SUM(D2:D{sal_end})", "", ""])
        _style_total_row(ws, total_row, len(headers), fill_hex="FEE2E2", border_hex="DC2626")
        ws.cell(row=total_row, column=4).number_format = _NUM_FMT

    _autofit_worksheet(ws)
    return sal_end


def _populate_diferencia_sheet(ws: Any, differences: list[DifferenceItem]) -> int:
    """Llena la hoja Diferencia con balances por producto y fila TOTAL."""
    ws.title = "Diferencia"
    headers = [
        "Codigo",
        "Producto",
        "Entradas_Unidades",
        "Salidas_Unidades",
        "Diferencia_Unidades",
        "Entradas_Area_m2",
        "Salidas_Area_m2",
        "Diferencia_Area_m2",
    ]
    ws.append(headers)
    _style_header_row(ws, 1, _SECTION_COLORS["Diferencia"], len(headers))

    for idx, diff in enumerate(differences, start=2):
        ws.append(
            [
                diff.code,
                diff.product_name,
                diff.qty_in,
                diff.qty_out,
                diff.qty_diff,
                round(diff.area_in, 4),
                round(diff.area_out, 4),
                round(diff.area_diff, 4),
            ]
        )
        for col_idx in (3, 4, 5):
            ws.cell(row=idx, column=col_idx).number_format = _NUM_FMT
        for col_idx in (6, 7, 8):
            ws.cell(row=idx, column=col_idx).number_format = _AREA_FMT

    diff_end = 1 + len(differences)
    if differences:
        total_row = diff_end + 1
        ws.append(
            [
                "TOTAL",
                "",
                f"=SUM(C2:C{diff_end})",
                f"=SUM(D2:D{diff_end})",
                f"=SUM(E2:E{diff_end})",
                f"=SUM(F2:F{diff_end})",
                f"=SUM(G2:G{diff_end})",
                f"=SUM(H2:H{diff_end})",
            ]
        )
        _style_total_row(ws, total_row, len(headers), fill_hex="E0E7FF", border_hex="4F46E5")
        for col_idx in (3, 4, 5):
            ws.cell(row=total_row, column=col_idx).number_format = _NUM_FMT
        for col_idx in (6, 7, 8):
            ws.cell(row=total_row, column=col_idx).number_format = _AREA_FMT

    _autofit_worksheet(ws)
    return diff_end


def _populate_totales_sheet(
    ws: Any,
    ingresos: list[MovementOut],
    salidas: list[MovementOut],
    differences: list[DifferenceItem],
    totals: dict[str, Any],
    ing_end: int,
    sal_end: int,
    diff_end: int,
    date_range_label: str,
) -> None:
    """Construye la hoja Totales con fórmulas dinámicas globales y por almacén."""
    ws.title = "Totales"

    # Banner principal
    ws.merge_cells("A1:G1")
    ws["A1"] = "RESUMEN DE CÁLCULOS Y TOTALES - DAYMSTOCK"
    _style_header_row(ws, 1, _SECTION_COLORS["Totales"], 7)
    ws.row_dimensions[1].height = 26

    ws.merge_cells("A2:G2")
    ws["A2"] = (
        f"Período: {date_range_label} | Generado: "
        f"{datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')}"
    )
    ws["A2"].font = Font(italic=True, color="475569")
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")

    # Sección Resumen General
    ws.merge_cells("A4:C4")
    ws["A4"] = "RESUMEN GENERAL"
    _style_header_row(ws, 4, "#1e293b", 3)

    general_headers = ["Concepto", "Total", "Unidad"]
    for col_idx, text in enumerate(general_headers, start=1):
        ws.cell(row=5, column=col_idx, value=text)
    _style_header_row(ws, 5, "#334155", 3)

    has_ing = bool(ingresos)
    has_sal = bool(salidas)
    has_diff = bool(differences)

    summary_rows: list[tuple[str, str | int, str, str, bool]] = [
        (
            "Total registros de ingresos",
            f"=COUNTA(Ingresos!A2:A{ing_end})" if has_ing else 0,
            "Registros",
            _INT_FMT,
            False,
        ),
        (
            "Total unidades ingresadas",
            f"=SUM(Ingresos!D2:D{ing_end})" if has_ing else 0,
            "Unidades",
            _NUM_FMT,
            False,
        ),
        (
            "Costo total de ingresos",
            f"=SUM(Ingresos!F2:F{ing_end})" if has_ing else 0,
            "Quetzales (Q)",
            _CURRENCY_FMT,
            False,
        ),
        (
            "Total registros de salidas",
            f"=COUNTA(Salidas!A2:A{sal_end})" if has_sal else 0,
            "Registros",
            _INT_FMT,
            False,
        ),
        (
            "Total unidades de salidas",
            f"=SUM(Salidas!D2:D{sal_end})" if has_sal else 0,
            "Unidades",
            _NUM_FMT,
            False,
        ),
        (
            "Diferencia neta de unidades (Ingresos - Salidas)",
            "=B7-B10",
            "Unidades",
            _NUM_FMT,
            True,
        ),
        (
            "Productos con movimientos",
            f"=COUNTA(Diferencia!A2:A{diff_end})" if has_diff else 0,
            "Productos",
            _INT_FMT,
            False,
        ),
        (
            "Área total ingresada",
            f"=SUM(Diferencia!F2:F{diff_end})" if has_diff else 0,
            "m²",
            _AREA_FMT,
            False,
        ),
        (
            "Área total salida",
            f"=SUM(Diferencia!G2:G{diff_end})" if has_diff else 0,
            "m²",
            _AREA_FMT,
            False,
        ),
        (
            "Diferencia neta de área",
            "=B13-B14",
            "m²",
            _AREA_FMT,
            True,
        ),
    ]

    highlight_fill = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")
    thin_border = Border(bottom=Side(style="thin", color="CBD5E1"))
    for offset, (concept, formula_val, unit, num_fmt, highlight) in enumerate(summary_rows):
        row_idx = 6 + offset
        c1 = ws.cell(row=row_idx, column=1, value=concept)
        c2 = ws.cell(row=row_idx, column=2, value=formula_val)
        c3 = ws.cell(row=row_idx, column=3, value=unit)
        c2.number_format = num_fmt
        c2.alignment = Alignment(horizontal="right", vertical="center")
        c3.alignment = Alignment(horizontal="center", vertical="center")
        for c in (c1, c2, c3):
            c.border = thin_border
            if highlight:
                c.fill = highlight_fill
                c.font = Font(bold=True, color="001F3F")

    # Sección Totales por Almacén
    ws.merge_cells("A17:G17")
    ws["A17"] = "TOTALES POR ALMACÉN"
    _style_header_row(ws, 17, "#1e293b", 7)

    wh_headers = [
        "Almacén",
        "Reg. Ingresos",
        "Unid. Ingresos",
        "Costo Ingresos (Q)",
        "Reg. Salidas",
        "Unid. Salidas",
        "Balance Unidades",
    ]
    for col_idx, text in enumerate(wh_headers, start=1):
        ws.cell(row=18, column=col_idx, value=text)
    _style_header_row(ws, 18, "#334155", 7)

    warehouses = totals["by_warehouse"]
    if warehouses:
        for idx, wh in enumerate(warehouses, start=19):
            ws.cell(row=idx, column=1, value=wh["warehouse"])
            ws.cell(
                row=idx,
                column=2,
                value=f'=COUNTIF(Ingresos!$G$2:$G${ing_end}, A{idx})' if has_ing else 0,
            ).number_format = _INT_FMT
            ws.cell(
                row=idx,
                column=3,
                value=f'=SUMIF(Ingresos!$G$2:$G${ing_end}, A{idx}, Ingresos!$D$2:$D${ing_end})'
                if has_ing
                else 0,
            ).number_format = _NUM_FMT
            ws.cell(
                row=idx,
                column=4,
                value=f'=SUMIF(Ingresos!$G$2:$G${ing_end}, A{idx}, Ingresos!$F$2:$F${ing_end})'
                if has_ing
                else 0,
            ).number_format = _CURRENCY_FMT
            ws.cell(
                row=idx,
                column=5,
                value=f'=COUNTIF(Salidas!$E$2:$E${sal_end}, A{idx})' if has_sal else 0,
            ).number_format = _INT_FMT
            ws.cell(
                row=idx,
                column=6,
                value=f'=SUMIF(Salidas!$E$2:$E${sal_end}, A{idx}, Salidas!$D$2:$D${sal_end})'
                if has_sal
                else 0,
            ).number_format = _NUM_FMT
            ws.cell(row=idx, column=7, value=f"=C{idx}-F{idx}").number_format = _NUM_FMT

        wh_end = 18 + len(warehouses)
        total_row = wh_end + 1
        ws.cell(row=total_row, column=1, value="TOTAL GENERAL")
        for col_idx in range(2, 8):
            col_letter = get_column_letter(col_idx)
            cell = ws.cell(
                row=total_row,
                column=col_idx,
                value=f"=SUM({col_letter}19:{col_letter}{wh_end})",
            )
            if col_idx in (2, 5):
                cell.number_format = _INT_FMT
            elif col_idx == 4:
                cell.number_format = _CURRENCY_FMT
            else:
                cell.number_format = _NUM_FMT
        _style_total_row(ws, total_row, 7, fill_hex="DBEAFE", border_hex="001F3F")
    else:
        ws.cell(row=19, column=1, value="Sin movimientos registrados en el período")

    _autofit_worksheet(ws, min_width=16, max_width=48)
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 46)


def generate_report_excel(
    ingresos: list[MovementOut],
    salidas: list[MovementOut],
    differences: list[DifferenceItem],
    date_range_label: str,
) -> bytes:
    """Genera un archivo Excel (.xlsx) completo con hojas Ingresos, Salidas, Diferencia y Totales."""
    wb = Workbook()
    ws_ingresos = wb.active
    ing_end = _populate_ingresos_sheet(ws_ingresos, ingresos)

    ws_salidas = wb.create_sheet("Salidas")
    sal_end = _populate_salidas_sheet(ws_salidas, salidas)

    ws_diferencia = wb.create_sheet("Diferencia")
    diff_end = _populate_diferencia_sheet(ws_diferencia, differences)

    totals = _compute_report_totals(ingresos, salidas, differences)
    ws_totales = wb.create_sheet("Totales")
    _populate_totales_sheet(
        ws_totales,
        ingresos,
        salidas,
        differences,
        totals,
        ing_end,
        sal_end,
        diff_end,
        date_range_label,
    )

    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def _pdf_cell(text: str, style: ParagraphStyle) -> Paragraph:
    """Envuelve texto en Paragraph escapado para permitir salto de línea en tablas PDF."""
    return Paragraph(escape(text or ""), style)


def _styled_pdf_table(
    data: list[list[Any]],
    col_widths: list[int],
    header_hex: str,
    has_total_row: bool = False,
    right_align_cols: tuple[int, ...] = (),
) -> Table:
    """Construye una tabla ReportLab con estilos uniformes y fila de total opcional."""
    table = Table(data, colWidths=col_widths, repeatRows=1)
    commands: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_hex)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (0, 0), (-1, 0), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for col_idx in right_align_cols:
        commands.append(("ALIGN", (col_idx, 1), (col_idx, -1), "RIGHT"))
    if has_total_row and len(data) > 1:
        commands.extend(
            [
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e2e8f0")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 1.0, colors.HexColor("#475569")),
            ]
        )
    table.setStyle(TableStyle(commands))
    return table


def generate_report_pdf(
    ingresos: list[MovementOut],
    salidas: list[MovementOut],
    differences: list[DifferenceItem],
    date_range_label: str,
) -> bytes:
    """Genera un PDF completo con Totales, Ingresos, Salidas y Diferencia de Medidas."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(letter),
        leftMargin=28,
        rightMargin=28,
        topMargin=28,
        bottomMargin=28,
    )
    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle(
        "PdfCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
    )
    section_style = ParagraphStyle(
        "PdfSection",
        parent=styles["Heading2"],
        fontSize=12,
        spaceBefore=10,
        spaceAfter=6,
        textColor=colors.HexColor("#001f3f"),
    )

    totals = _compute_report_totals(ingresos, salidas, differences)
    elements: list[Any] = [
        Paragraph("<b>Reporte Completo de Inventario - DaymStock</b>", styles["Title"]),
        Paragraph(escape(date_range_label), styles["Normal"]),
        Paragraph(
            f"Generado el: {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')}",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]

    # Sección 1: Resumen de Cálculos y Totales
    elements.append(Paragraph("1. Resumen de Cálculos y Totales", section_style))
    general_rows = [
        ["Concepto", "Total", "Unidad"],
        ["Total registros de ingresos", format_number(totals["ingreso_count"], 0), "Registros"],
        ["Total unidades ingresadas", format_number(totals["ingreso_qty"], 0), "Unidades"],
        ["Costo total de ingresos", f"Q{format_currency(totals['ingreso_cost'])}", "Quetzales (Q)"],
        ["Total registros de salidas", format_number(totals["salida_count"], 0), "Registros"],
        ["Total unidades de salidas", format_number(totals["salida_qty"], 0), "Unidades"],
        [
            "Diferencia neta de unidades (Ingresos - Salidas)",
            format_number(totals["net_qty"], 0),
            "Unidades",
        ],
        ["Productos con movimientos", format_number(totals["products_count"], 0), "Productos"],
        ["Área total ingresada", format_number(totals["area_in"]), "m²"],
        ["Área total salida", format_number(totals["area_out"]), "m²"],
        ["Diferencia neta de área", format_number(totals["area_diff"]), "m²"],
    ]
    elements.append(
        _styled_pdf_table(
            general_rows,
            col_widths=[420, 176, 140],
            header_hex=_SECTION_COLORS["Totales"],
            right_align_cols=(1,),
        )
    )
    elements.append(Spacer(1, 10))

    warehouses = totals["by_warehouse"]
    if warehouses:
        wh_rows: list[list[Any]] = [
            [
                "Almacén",
                "Reg. Ing.",
                "Unid. Ing.",
                "Costo Ing. (Q)",
                "Reg. Sal.",
                "Unid. Sal.",
                "Balance (U)",
            ]
        ]
        for wh in warehouses:
            wh_rows.append(
                [
                    _pdf_cell(wh["warehouse"], cell_style),
                    format_number(wh["ingreso_count"], 0),
                    format_number(wh["ingreso_qty"], 0),
                    f"Q{format_currency(wh['ingreso_cost'])}",
                    format_number(wh["salida_count"], 0),
                    format_number(wh["salida_qty"], 0),
                    format_number(wh["net_qty"], 0),
                ]
            )
        wh_rows.append(
            [
                "TOTAL GENERAL",
                format_number(totals["ingreso_count"], 0),
                format_number(totals["ingreso_qty"], 0),
                f"Q{format_currency(totals['ingreso_cost'])}",
                format_number(totals["salida_count"], 0),
                format_number(totals["salida_qty"], 0),
                format_number(totals["net_qty"], 0),
            ]
        )
        elements.append(
            _styled_pdf_table(
                wh_rows,
                col_widths=[156, 90, 95, 115, 90, 95, 95],
                header_hex="#1e293b",
                has_total_row=True,
                right_align_cols=(1, 2, 3, 4, 5, 6),
            )
        )
        elements.append(Spacer(1, 12))

    # Sección 2: Ingresos
    elements.append(Paragraph("2. Reporte de Ingresos", section_style))
    ing_headers = [
        "Fecha",
        "Producto",
        "Medidas",
        "Cant.",
        "Costo Unit.",
        "Total (Q)",
        "Almacén",
        "Notas",
    ]
    if ingresos:
        ing_rows: list[list[Any]] = [ing_headers]
        for mov in ingresos:
            line_total = float(mov.cost or 0.0) * float(mov.quantity)
            ing_rows.append(
                [
                    format_datetime(mov.date),
                    _pdf_cell(mov.product_name, cell_style),
                    _format_measures(mov),
                    format_number(mov.quantity, 0),
                    f"Q{format_currency(mov.cost)}" if mov.cost else "-",
                    f"Q{format_currency(line_total)}" if mov.cost else "-",
                    _pdf_cell(mov.warehouse, cell_style),
                    _pdf_cell(mov.notes or "", cell_style),
                ]
            )
        ing_rows.append(
            [
                "TOTAL",
                "",
                "",
                format_number(totals["ingreso_qty"], 0),
                "",
                f"Q{format_currency(totals['ingreso_cost'])}",
                "",
                "",
            ]
        )
        elements.append(
            _styled_pdf_table(
                ing_rows,
                col_widths=[82, 130, 82, 54, 78, 82, 88, 140],
                header_hex=_SECTION_COLORS["Ingresos"],
                has_total_row=True,
                right_align_cols=(3, 4, 5),
            )
        )
    else:
        elements.append(
            _styled_pdf_table(
                [ing_headers, ["Sin registros de ingresos"] + [""] * (len(ing_headers) - 1)],
                col_widths=[82, 130, 82, 54, 78, 82, 88, 140],
                header_hex=_SECTION_COLORS["Ingresos"],
            )
        )
    elements.append(Spacer(1, 12))

    # Sección 3: Salidas
    elements.append(Paragraph("3. Reporte de Salidas", section_style))
    sal_headers = ["Fecha", "Producto", "Medidas", "Cant.", "Almacén", "Notas"]
    if salidas:
        sal_rows: list[list[Any]] = [sal_headers]
        for mov in salidas:
            sal_rows.append(
                [
                    format_datetime(mov.date),
                    _pdf_cell(mov.product_name, cell_style),
                    _format_measures(mov),
                    format_number(mov.quantity, 0),
                    _pdf_cell(mov.warehouse, cell_style),
                    _pdf_cell(mov.notes or "", cell_style),
                ]
            )
        sal_rows.append(["TOTAL", "", "", format_number(totals["salida_qty"], 0), "", ""])
        elements.append(
            _styled_pdf_table(
                sal_rows,
                col_widths=[92, 170, 98, 66, 110, 200],
                header_hex=_SECTION_COLORS["Salidas"],
                has_total_row=True,
                right_align_cols=(3,),
            )
        )
    else:
        elements.append(
            _styled_pdf_table(
                [sal_headers, ["Sin registros de salidas"] + [""] * (len(sal_headers) - 1)],
                col_widths=[92, 170, 98, 66, 110, 200],
                header_hex=_SECTION_COLORS["Salidas"],
            )
        )
    elements.append(Spacer(1, 12))

    # Sección 4: Diferencia de Medidas
    elements.append(Paragraph("4. Diferencia de Medidas", section_style))
    diff_headers = [
        "Código",
        "Producto",
        "Entrada (U)",
        "Salida (U)",
        "Diferencia (U)",
        "Area Ent. (m²)",
        "Area Sal. (m²)",
        "Dif. Area (m²)",
    ]
    if differences:
        diff_rows: list[list[Any]] = [diff_headers]
        for d in differences:
            diff_rows.append(
                [
                    d.code,
                    _pdf_cell(d.product_name, cell_style),
                    format_number(d.qty_in, 0),
                    format_number(d.qty_out, 0),
                    format_number(d.qty_diff, 0),
                    format_number(d.area_in),
                    format_number(d.area_out),
                    format_number(d.area_diff),
                ]
            )
        diff_rows.append(
            [
                "TOTAL",
                "",
                format_number(sum(d.qty_in for d in differences), 0),
                format_number(sum(d.qty_out for d in differences), 0),
                format_number(sum(d.qty_diff for d in differences), 0),
                format_number(totals["area_in"]),
                format_number(totals["area_out"]),
                format_number(totals["area_diff"]),
            ]
        )
        elements.append(
            _styled_pdf_table(
                diff_rows,
                col_widths=[76, 180, 74, 74, 82, 82, 82, 86],
                header_hex=_SECTION_COLORS["Diferencia"],
                has_total_row=True,
                right_align_cols=(2, 3, 4, 5, 6, 7),
            )
        )
    else:
        elements.append(
            _styled_pdf_table(
                [diff_headers, ["Sin registros"] + [""] * (len(diff_headers) - 1)],
                col_widths=[76, 180, 74, 74, 82, 82, 82, 86],
                header_hex=_SECTION_COLORS["Diferencia"],
            )
        )

    doc.build(elements)
    return buffer.getvalue()
