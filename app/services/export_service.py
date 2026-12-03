from datetime import datetime, timezone
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.movement import MovementOut
from app.schemas.report import DifferenceItem, ReportTab
from app.utils import format_currency, format_datetime, format_number

_TAB_COLORS: dict[str, str] = {
    "Ingreso": "#16a34a",
    "Salida": "#dc2626",
    "Diferencia": "#4f46e5",
}


def _build_report_rows(
    tab: ReportTab,
    movements: list[MovementOut],
    differences: list[DifferenceItem],
) -> tuple[list[str], list[list[str | float]]]:
    """Construye encabezados y filas normalizadas para exportación PDF/Excel."""
    if tab == "Diferencia":
        headers = [
            "Código",
            "Producto",
            "Cant. Entrada",
            "Cant. Salida",
            "Diferencia",
            "Area Ent. (m2)",
            "Area Sal. (m2)",
            "Dif. Area (m2)",
        ]
        rows: list[list[str | float]] = [
            [
                d.code,
                d.product_name,
                format_number(d.qty_in, 0),
                format_number(d.qty_out, 0),
                format_number(d.qty_diff, 0),
                format_number(d.area_in),
                format_number(d.area_out),
                format_number(d.area_diff),
            ]
            for d in differences
        ]
        return headers, rows

    headers = ["Fecha", "Producto", "Medidas", "Cantidad"]
    if tab == "Ingreso":
        headers.extend(["Costo Unit.", "Total"])
    headers.extend(["Almacén", "Notas"])

    rows = []
    for mov in movements:
        measures = (
            f"{format_number(mov.height)}m x {format_number(mov.width)}m"
            if mov.height and mov.width
            else "-"
        )
        row: list[str | float] = [
            format_datetime(mov.date),
            mov.product_name,
            measures,
            format_number(mov.quantity, 0),
        ]
        if tab == "Ingreso":
            row.append(f"Q{format_currency(mov.cost)}" if mov.cost else "-")
            row.append(
                f"Q{format_currency(mov.cost * mov.quantity)}" if mov.cost else "-"
            )
        row.extend([mov.warehouse, mov.notes or ""])
        rows.append(row)

    return headers, rows


def generate_report_pdf(
    tab: ReportTab,
    movements: list[MovementOut],
    differences: list[DifferenceItem],
    date_range_label: str,
) -> bytes:
    """Genera un reporte en formato PDF usando ReportLab."""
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
    elements = [
        Paragraph(f"<b>Reporte de {tab} - DaymStock</b>", styles["Title"]),
        Paragraph(date_range_label, styles["Normal"]),
        Paragraph(
            f"Generado el: {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')}",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    headers, rows = _build_report_rows(tab, movements, differences)
    table_data = [headers] + (rows if rows else [["Sin registros"] + [""] * (len(headers) - 1)])

    table = Table(table_data, repeatRows=1)
    header_bg = colors.HexColor(_TAB_COLORS.get(tab, "#1f2937"))
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    return buffer.getvalue()


def generate_report_excel(
    tab: ReportTab,
    movements: list[MovementOut],
    differences: list[DifferenceItem],
) -> bytes:
    """Genera un archivo Excel (.xlsx) con openpyxl."""
    wb = Workbook()
    ws = wb.active
    ws.title = tab

    if tab == "Diferencia":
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
        raw_rows: list[list[str | float]] = [
            [
                d.code,
                d.product_name,
                d.qty_in,
                d.qty_out,
                d.qty_diff,
                round(d.area_in, 4),
                round(d.area_out, 4),
                round(d.area_diff, 4),
            ]
            for d in differences
        ]
    else:
        headers, raw_rows = _build_report_rows(tab, movements, differences)
        # Reemplaza cantidad formateada por valor numérico en Excel
        for idx, mov in enumerate(movements):
            raw_rows[idx][3] = mov.quantity

    ws.append(headers)
    header_hex = _TAB_COLORS.get(tab, "#1f2937").lstrip("#")
    header_fill = PatternFill(start_color=header_hex, end_color=header_hex, fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in raw_rows:
        ws.append(row)

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 42)

    output = BytesIO()
    wb.save(output)
    return output.getvalue()
