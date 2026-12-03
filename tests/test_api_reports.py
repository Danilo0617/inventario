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

    # Exportar PDF
    pdf_resp = client.get(
        "/api/v1/reports/export/pdf?tab=Diferencia&show_all=true",
        headers=admin_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    # Exportar Excel
    xlsx_resp = client.get(
        "/api/v1/reports/export/excel?tab=Diferencia&show_all=true",
        headers=admin_headers,
    )
    assert xlsx_resp.status_code == 200
    wb = load_workbook(BytesIO(xlsx_resp.content))
    ws = wb["Diferencia"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "Codigo"
    assert rows[1][0] == "GRA-01"
    assert rows[1][7] == 9.5
