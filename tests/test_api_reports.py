from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook


def test_difference_report_and_pdf_excel_exports(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    opts = client.get("/api/v1/products/options", headers=admin_headers).json()
    m2_unit = next(u for u in opts["unidades_medida"] if u["es_medida"])

    prod = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "sku": "GRA-01",
            "nombre": "Granito Negro",
            "unidad_medida_id": m2_unit["id"],
            "alto": 2.0,
            "ancho": 1.5,
            "costo_unitario": 250.0,
            "precio_venta": 400.0,
        },
    ).json()
    pid = prod["id"]

    # Ingreso Principal: 4 planchas (2.0 x 1.5 = 12.0 m²) x Q300
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Ingreso",
            "product_id": pid,
            "alto": 2.0,
            "ancho": 1.5,
            "piezas": 4,
            "warehouse": "Principal",
            "cost": 300.0,
        },
    )
    # Ingreso Showroom: 2 planchas (2.0 x 1.5 = 6.0 m²) x Q200
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Ingreso",
            "product_id": pid,
            "alto": 2.0,
            "ancho": 1.5,
            "piezas": 2,
            "warehouse": "Showroom",
            "cost": 200.0,
        },
    )
    # Salida Principal: corte 1.0 x 0.5 = 0.5 m²
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": pid,
            "alto": 1.0,
            "ancho": 0.5,
            "warehouse": "Principal",
        },
    )
    # Salida Showroom: 2 cortes de 1.0 x 1.0 = 2.0 m²
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": pid,
            "alto": 1.0,
            "ancho": 1.0,
            "piezas": 2,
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
    assert item["qty_in"] == 18.0
    assert item["qty_out"] == 2.5
    assert item["qty_diff"] == 15.5
    assert item["area_in"] == 18.0
    assert item["area_out"] == 2.5
    assert item["area_diff"] == 15.5
    assert item["stock_actual"] == 15.5

    # Exportar PDF completo
    pdf_resp = client.get(
        "/api/v1/reports/export/pdf?show_all=true",
        headers=admin_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert "reporte-completo-todos.pdf" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF")

    # Exportar Excel completo
    xlsx_resp = client.get(
        "/api/v1/reports/export/excel?tab=Diferencia&show_all=true",
        headers=admin_headers,
    )
    assert xlsx_resp.status_code == 200
    assert "reporte-completo-todos.xlsx" in xlsx_resp.headers["content-disposition"]

    wb = load_workbook(BytesIO(xlsx_resp.content), data_only=False)
    assert wb.sheetnames == ["Ingresos", "Salidas", "Balance", "Totales"]

    # Hoja Ingresos
    ing_rows = list(wb["Ingresos"].iter_rows(values_only=True))
    assert ing_rows[0][0] == "Fecha"
    assert len(ing_rows) == 4  # encabezado + 2 ingresos + TOTAL
    assert ing_rows[1][2] == "Granito Negro"
    assert ing_rows[1][4] == "2m x 1.5m"
    assert ing_rows[1][7] == "=F2*G2"
    assert ing_rows[3][0] == "TOTAL"
    assert ing_rows[3][5] == "=SUM(F2:F3)"
    assert ing_rows[3][7] == "=SUM(H2:H3)"

    # Hoja Salidas
    sal_rows = list(wb["Salidas"].iter_rows(values_only=True))
    assert sal_rows[0][0] == "Fecha"
    assert len(sal_rows) == 4  # encabezado + 2 salidas + TOTAL
    assert {sal_rows[1][5], sal_rows[2][5]} == {0.5, 2.0}
    assert sal_rows[3][0] == "TOTAL"
    assert sal_rows[3][5] == "=SUM(F2:F3)"

    # Hoja Balance
    bal_rows = list(wb["Balance"].iter_rows(values_only=True))
    assert bal_rows[0][0] == "SKU"
    assert bal_rows[1][0] == "GRA-01"
    assert bal_rows[1][8] == 15.5  # Dif_Area_m2
    assert bal_rows[1][9] == 15.5  # Stock_Actual
    assert bal_rows[2][0] == "TOTAL"
    assert bal_rows[2][3] == "=SUM(D2:D2)"
    assert bal_rows[2][8] == "=SUM(I2:I2)"
    assert bal_rows[2][11] == "=SUM(L2:L2)"

    # Hoja Totales (cálculos globales, áreas y almacenes)
    ws_totales = wb["Totales"]
    assert ws_totales["A1"].value == "RESUMEN DE CÁLCULOS Y TOTALES - DAYMSTOCK"
    assert ws_totales["B6"].value == "=COUNTA(Ingresos!A2:A3)"
    assert ws_totales["B7"].value == "=SUM(Ingresos!F2:F3)"
    assert ws_totales["B8"].value == "=SUM(Ingresos!H2:H3)"
    assert ws_totales["B9"].value == "=COUNTA(Salidas!A2:A3)"
    assert ws_totales["B10"].value == "=SUM(Salidas!F2:F3)"
    assert ws_totales["B11"].value == "=B7-B10"
    assert ws_totales["B12"].value == "=COUNTA(Balance!A2:A2)"
    assert ws_totales["B13"].value == "=SUM(Balance!G2:G2)"
    assert ws_totales["B14"].value == "=SUM(Balance!H2:H2)"
    assert ws_totales["B15"].value == "=B13-B14"
    assert ws_totales["B16"].value == "=SUM(Balance!J2:J2)"
    assert ws_totales["B17"].value == "=SUM(Balance!L2:L2)"

    assert ws_totales["A21"].value == "Principal"
    assert str(ws_totales["B21"].value).startswith("=COUNTIF(")
    assert str(ws_totales["C21"].value).startswith("=SUMIF(")
    assert ws_totales["A22"].value == "Showroom"
    assert ws_totales["A23"].value == "TOTAL GENERAL"
    assert ws_totales["B23"].value == "=SUM(B21:B22)"
    assert ws_totales["G23"].value == "=SUM(G21:G22)"
