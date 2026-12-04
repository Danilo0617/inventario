from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook


def test_difference_report_and_pdf_excel_exports(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    # Crear plancha con medidas por defecto 2.0m x 1.5m = 3.0m²
    prod = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "GRA-01",
            "name": "Granito Negro",
            "type": "Plancha",
            "height": 2.0,
            "width": 1.5,
        },
    ).json()
    pid = prod["id"]

    # Ingreso por cantidad: 4 planchas -> área = 2.0 * 1.5 * 4 = 12.0 m²
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Ingreso",
            "product_id": pid,
            "quantity": 4,
            "warehouse": "Principal",
            "cost": 300.0,
        },
    )
    # Salida por medida con quantity=0 (1.0 * 0.5 * 1 = 0.5 m²)
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": pid,
            "quantity": 0,
            "height": 1.0,
            "width": 0.5,
            "warehouse": "Principal",
        },
    )
    # Salida por medida con quantity=2 (1.0 * 1.0 * 2 = 2.0 m²)
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": pid,
            "quantity": 2,
            "height": 1.0,
            "width": 1.0,
            "warehouse": "Showroom",
        },
    )

    rep_resp = client.get(
        "/api/v1/reports?tab=Diferencia&show_all=true", headers=admin_headers
    )
    assert rep_resp.status_code == 200
    diffs = rep_resp.json()["differences"]
    assert len(diffs) == 1
    item = diffs[0]
    assert item["qty_in"] == 4
    assert item["qty_out"] == 2
    assert item["qty_diff"] == 2
    assert item["area_in"] == 12.0
    assert item["area_out"] == 2.5
    assert item["area_diff"] == 9.5

    # Exportar PDF completo (sin depender del tab seleccionado)
    pdf_resp = client.get(
        "/api/v1/reports/export/pdf?show_all=true",
        headers=admin_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert "reporte-completo-todos.pdf" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF")

    # Exportar Excel completo (compatible con o sin ?tab=...)
    xlsx_resp = client.get(
        "/api/v1/reports/export/excel?tab=Diferencia&show_all=true",
        headers=admin_headers,
    )
    assert xlsx_resp.status_code == 200
    assert "reporte-completo-todos.xlsx" in xlsx_resp.headers["content-disposition"]

    wb = load_workbook(BytesIO(xlsx_resp.content), data_only=False)
    assert wb.sheetnames == ["Ingresos", "Salidas", "Diferencia", "Totales"]

    # Hoja Ingresos
    ing_rows = list(wb["Ingresos"].iter_rows(values_only=True))
    assert ing_rows[0][0] == "Fecha"
    assert ing_rows[1][1] == "Granito Negro"
    assert ing_rows[1][3] == 4.0
    assert ing_rows[1][4] == 300.0
    assert ing_rows[1][5] == "=D2*E2"
    assert ing_rows[2][0] == "TOTAL"
    assert ing_rows[2][3] == "=SUM(D2:D2)"
    assert ing_rows[2][5] == "=SUM(F2:F2)"

    # Hoja Salidas
    sal_rows = list(wb["Salidas"].iter_rows(values_only=True))
    assert sal_rows[0][0] == "Fecha"
    assert len(sal_rows) == 4  # encabezado + 2 salidas + fila TOTAL
    assert {sal_rows[1][3], sal_rows[2][3]} == {0.0, 2.0}
    assert sal_rows[3][0] == "TOTAL"
    assert sal_rows[3][3] == "=SUM(D2:D3)"

    # Hoja Diferencia
    diff_rows = list(wb["Diferencia"].iter_rows(values_only=True))
    assert diff_rows[0][0] == "Codigo"
    assert diff_rows[1][0] == "GRA-01"
    assert diff_rows[1][7] == 9.5
    assert diff_rows[2][0] == "TOTAL"
    assert diff_rows[2][2] == "=SUM(C2:C2)"
    assert diff_rows[2][7] == "=SUM(H2:H2)"

    # Hoja Totales (cálculos globales y por almacén)
    ws_totales = wb["Totales"]
    assert ws_totales["A1"].value == "RESUMEN DE CÁLCULOS Y TOTALES - DAYMSTOCK"
    assert ws_totales["B6"].value == "=COUNTA(Ingresos!A2:A2)"
    assert ws_totales["B7"].value == "=SUM(Ingresos!D2:D2)"
    assert ws_totales["B8"].value == "=SUM(Ingresos!F2:F2)"
    assert ws_totales["B9"].value == "=COUNTA(Salidas!A2:A3)"
    assert ws_totales["B10"].value == "=SUM(Salidas!D2:D3)"
    assert ws_totales["B11"].value == "=B7-B10"
    assert ws_totales["B12"].value == "=COUNTA(Diferencia!A2:A2)"
    assert ws_totales["B13"].value == "=SUM(Diferencia!F2:F2)"
    assert ws_totales["B14"].value == "=SUM(Diferencia!G2:G2)"
    assert ws_totales["B15"].value == "=B13-B14"

    assert ws_totales["A19"].value == "Principal"
    assert str(ws_totales["B19"].value).startswith("=COUNTIF(")
    assert str(ws_totales["C19"].value).startswith("=SUMIF(")
    assert ws_totales["A20"].value == "Showroom"
    assert ws_totales["A21"].value == "TOTAL GENERAL"
    assert ws_totales["B21"].value == "=SUM(B19:B20)"
    assert ws_totales["G21"].value == "=SUM(G19:G20)"
