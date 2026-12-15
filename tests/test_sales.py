import json

from fastapi.testclient import TestClient


def _seed_product_with_stock(
    client: TestClient,
    admin_headers: dict[str, str],
) -> tuple[int, int]:
    """Crea un producto en m² y uno por unidad con stock inicial en Principal."""
    opts = client.get("/api/v1/products/options", headers=admin_headers).json()
    m2_unit = next(u for u in opts["unidades_medida"] if u["es_medida"])
    und_unit = next(u for u in opts["unidades_medida"] if not u["es_medida"])

    p_m2 = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "sku": "CUA-VTA-01",
            "nombre": "Cuarzo Venta Test",
            "unidad_medida_id": m2_unit["id"],
            "alto": 1.6,
            "ancho": 3.2,
            "costo_unitario": 400.0,
            "precio_venta": 650.0,
            "impuesto_porcentaje": 12.0,
        },
    ).json()
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Ingreso",
            "product_id": p_m2["id"],
            "alto": 1.6,
            "ancho": 3.2,
            "piezas": 4,
            "warehouse": "Principal",
            "cost": 400.0,
        },
    )

    p_und = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "sku": "ACC-VTA-01",
            "nombre": "Grifería Venta Test",
            "unidad_medida_id": und_unit["id"],
            "costo_unitario": 150.0,
            "precio_venta": 300.0,
            "impuesto_porcentaje": 0.0,
        },
    ).json()
    client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Ingreso",
            "product_id": p_und["id"],
            "quantity": 10,
            "warehouse": "Principal",
            "cost": 150.0,
        },
    )
    return p_m2["id"], p_und["id"]


def test_sales_with_optional_invoicing_pdf_and_cancel_api(
    client: TestClient,
    admin_headers: dict[str, str],
    employee_headers: dict[str, str],
    reader_headers: dict[str, str],
) -> None:
    p_m2_id, p_und_id = _seed_product_with_stock(client, admin_headers)

    # 1. Cliente inicial Consumidor Final + creación de cliente jurídico
    customers = client.get("/api/v1/sales/customers", headers=employee_headers).json()
    assert any(c["codigo"] == "CF" for c in customers)

    cust_resp = client.post(
        "/api/v1/sales/customers",
        headers=employee_headers,
        json={
            "tipo_persona": "JURIDICA",
            "tipo_documento": "NIT",
            "numero_documento": "9876543-2",
            "razon_social": "Constructora Mármol S.A.",
            "telefono": "5555-1234",
            "direccion": "Zona 10, Guatemala",
        },
    )
    assert cust_resp.status_code == 201
    cust_id = cust_resp.json()["id"]

    # Lector no puede crear clientes ni registrar ventas
    assert (
        client.post(
            "/api/v1/sales/customers",
            headers=reader_headers,
            json={
                "tipo_persona": "NATURAL",
                "numero_documento": "1111111-1",
                "nombres": "Bloqueado",
            },
        ).status_code
        == 403
    )

    # 2. Venta SIN emitir factura inmediata (descuenta stock: 20.48 - 5.12 = 15.36 m²)
    sale1_resp = client.post(
        "/api/v1/sales",
        headers=employee_headers,
        json={
            "cliente_id": cust_id,
            "items": [
                {
                    "product_id": p_m2_id,
                    "alto": 1.6,
                    "ancho": 3.2,
                    "piezas": 1,
                    "precio_unitario": 700.0,
                    "impuesto_porcentaje": 12.0,
                }
            ],
            "observaciones": "Venta sin factura inmediata",
            "emitir_factura": False,
        },
    )
    assert sale1_resp.status_code == 201
    sale1 = sale1_resp.json()
    assert sale1["estado"] == "CONFIRMADA"
    assert sale1["factura"] is None
    assert round(sale1["subtotal"], 2) == 3584.0
    assert round(sale1["impuestos"], 2) == 430.08
    assert round(sale1["total"], 2) == 4014.08

    prod_m2_after = client.get(f"/api/v1/products/{p_m2_id}", headers=admin_headers).json()
    assert round(prod_m2_after["stock_actual"], 2) == 15.36

    # 3. Emitir factura posteriormente para la venta 1
    inv1_resp = client.post(
        f"/api/v1/sales/{sale1['id']}/invoice",
        headers=employee_headers,
        json={"serie": "A", "metodo_pago": "TRANSFERENCIA", "marcar_pagada": False},
    )
    assert inv1_resp.status_code == 201
    inv1 = inv1_resp.json()
    assert inv1["serie"] == "A"
    assert inv1["numero_factura"] == "000001"
    assert inv1["estado"] == "EMITIDA"

    # Re-facturar la misma venta debe fallar con 409
    dup_inv = client.post(
        f"/api/v1/sales/{sale1['id']}/invoice",
        headers=employee_headers,
        json={"serie": "A", "metodo_pago": "EFECTIVO"},
    )
    assert dup_inv.status_code == 409

    # Marcar pagada y descargar PDF de la factura
    paid_resp = client.post(
        f"/api/v1/sales/invoices/{inv1['id']}/pay",
        headers=employee_headers,
    )
    assert paid_resp.status_code == 200
    assert paid_resp.json()["estado"] == "PAGADA"

    pdf_resp = client.get(
        f"/api/v1/sales/invoices/{inv1['id']}/pdf",
        headers=reader_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    # 4. Venta CON factura inmediata y anulación posterior por Admon (restaura stock)
    sale2_resp = client.post(
        "/api/v1/sales",
        headers=employee_headers,
        json={
            "items": [
                {
                    "product_id": p_und_id,
                    "quantity": 3,
                    "precio_unitario": 300.0,
                    "descuento": 50.0,
                    "impuesto_porcentaje": 12.0,
                }
            ],
            "emitir_factura": True,
            "serie": "A",
            "metodo_pago": "EFECTIVO",
            "marcar_pagada": True,
        },
    )
    assert sale2_resp.status_code == 201
    sale2 = sale2_resp.json()
    assert sale2["estado"] == "FACTURADA"
    assert sale2["factura"] is not None
    assert sale2["factura"]["numero_factura"] == "000002"
    assert sale2["factura"]["estado"] == "PAGADA"
    assert round(sale2["subtotal"], 2) == 850.0
    assert round(sale2["impuestos"], 2) == 102.0
    assert round(sale2["total"], 2) == 952.0

    assert round(client.get(f"/api/v1/products/{p_und_id}", headers=admin_headers).json()["stock_actual"], 2) == 7.0

    # Empleado no puede anular ventas
    assert (
        client.post(f"/api/v1/sales/{sale2['id']}/cancel", headers=employee_headers).status_code
        == 403
    )

    # Admin anula la venta 2 -> factura ANULADA y stock restaurado a 10
    cancel_resp = client.post(
        f"/api/v1/sales/{sale2['id']}/cancel",
        headers=admin_headers,
    )
    assert cancel_resp.status_code == 200
    canceled = cancel_resp.json()
    assert canceled["estado"] == "CANCELADA"
    assert canceled["factura"]["estado"] == "ANULADA"
    assert round(client.get(f"/api/v1/products/{p_und_id}", headers=admin_headers).json()["stock_actual"], 2) == 10.0


def test_web_sales_flow_with_invoice_option(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    _p_m2_id, p_und_id = _seed_product_with_stock(client, admin_headers)

    client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )

    page = client.get("/sales")
    assert page.status_code == 200
    assert "Ventas y Facturación" in page.text
    assert "Emitir factura al guardar esta venta" in page.text

    # Crear cliente vía HTMX
    cust_resp = client.post(
        "/sales/customers",
        data={
            "tipo_persona": "NATURAL",
            "tipo_documento": "NIT",
            "numero_documento": "5544332-1",
            "nombres": "Ana",
            "apellidos": "López",
        },
    )
    assert cust_resp.status_code == 200
    assert "Ana López" in cust_resp.text

    # Registrar venta sin factura desde formulario web HTMX
    sale_resp = client.post(
        "/sales",
        data={
            "items_json": json.dumps(
                [
                    {
                        "product_id": p_und_id,
                        "quantity": 2,
                        "precio_unitario": 300.0,
                        "descuento": 0.0,
                        "impuesto_porcentaje": 12.0,
                    }
                ]
            ),
            "observaciones": "Pedido web",
        },
    )
    assert sale_resp.status_code == 200
    assert "OV-" in sale_resp.text
    assert "Facturar" in sale_resp.text

    sales_list = client.get("/api/v1/sales", headers=admin_headers).json()
    sale_id = sales_list[0]["id"]

    # Abrir modal de facturación y emitir factura desde web
    modal_resp = client.get(f"/sales/{sale_id}/invoice-modal")
    assert modal_resp.status_code == 200
    assert "Emitir Factura" in modal_resp.text

    invoiced_resp = client.post(
        f"/sales/{sale_id}/invoice",
        data={"serie": "B", "metodo_pago": "TARJETA", "marcar_pagada": "true"},
    )
    assert invoiced_resp.status_code == 200
    assert "B-000001" in invoiced_resp.text
    assert "PAGADA" in invoiced_resp.text


def test_sales_with_additional_services_api_and_web(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    _p_m2_id, p_und_id = _seed_product_with_stock(client, admin_headers)

    # 1. Venta mixta (1 producto + 2 servicios distintos) con factura inmediata
    mixed_resp = client.post(
        "/api/v1/sales",
        headers=admin_headers,
        json={
            "items": [
                {
                    "tipo_item": "PRODUCTO",
                    "product_id": p_und_id,
                    "quantity": 2,
                    "precio_unitario": 300.0,
                    "impuesto_porcentaje": 12.0,
                },
                {
                    "tipo_item": "SERVICIO",
                    "descripcion": "Instalación de piezas de baño",
                    "quantity": 1,
                    "precio_unitario": 450.0,
                    "impuesto_porcentaje": 12.0,
                },
                {
                    "tipo_item": "SERVICIO",
                    "descripcion": "Flete y entrega a domicilio",
                    "quantity": 1,
                    "precio_unitario": 150.0,
                    "impuesto_porcentaje": 0.0,
                },
            ],
            "emitir_factura": True,
            "serie": "S",
            "metodo_pago": "TRANSFERENCIA",
            "marcar_pagada": True,
        },
    )
    assert mixed_resp.status_code == 201
    mixed = mixed_resp.json()
    assert len(mixed["detalles"]) == 3
    assert [d["tipo_item"] for d in mixed["detalles"]] == ["PRODUCTO", "SERVICIO", "SERVICIO"]
    assert mixed["factura"] is not None
    assert len(mixed["factura"]["detalles"]) == 3
    assert [d["tipo_item"] for d in mixed["factura"]["detalles"]] == [
        "PRODUCTO",
        "SERVICIO",
        "SERVICIO",
    ]
    assert round(mixed["subtotal"], 2) == 1200.0
    assert round(mixed["impuestos"], 2) == 126.0
    assert round(mixed["total"], 2) == 1326.0

    # Solo descuenta el producto (10 - 2 = 8)
    assert (
        round(
            client.get(f"/api/v1/products/{p_und_id}", headers=admin_headers).json()[
                "stock_actual"
            ],
            2,
        )
        == 8.0
    )

    # Descarga PDF de factura mixta
    inv_id = mixed["factura"]["id"]
    pdf_resp = client.get(f"/api/v1/sales/invoices/{inv_id}/pdf", headers=admin_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    # Anular venta mixta restaura solo el producto (8 + 2 = 10)
    cancel_resp = client.post(
        f"/api/v1/sales/{mixed['id']}/cancel",
        headers=admin_headers,
    )
    assert cancel_resp.status_code == 200
    assert (
        round(
            client.get(f"/api/v1/products/{p_und_id}", headers=admin_headers).json()[
                "stock_actual"
            ],
            2,
        )
        == 10.0
    )

    # 2. Venta únicamente de servicios (sin productos) con factura
    svc_only_resp = client.post(
        "/api/v1/sales",
        headers=admin_headers,
        json={
            "items": [
                {
                    "tipo_item": "SERVICIO",
                    "descripcion": "Pulido y sellado en sitio",
                    "quantity": 3,
                    "precio_unitario": 200.0,
                    "impuesto_porcentaje": 12.0,
                }
            ],
            "emitir_factura": True,
            "serie": "S",
            "metodo_pago": "EFECTIVO",
        },
    )
    assert svc_only_resp.status_code == 201
    svc_only = svc_only_resp.json()
    assert svc_only["detalles"][0]["producto_id"] is None
    assert svc_only["detalles"][0]["tipo_item"] == "SERVICIO"
    assert round(svc_only["total"], 2) == 672.0

    # 3. Flujo web HTMX con botón Agregar Servicio y detalle de factura
    client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    sales_page = client.get("/sales")
    assert sales_page.status_code == 200
    assert "Agregar Servicio" in sales_page.text

    web_mixed = client.post(
        "/sales",
        data={
            "items_json": json.dumps(
                [
                    {
                        "tipo_item": "PRODUCTO",
                        "product_id": p_und_id,
                        "quantity": 1,
                        "precio_unitario": 300.0,
                        "descuento": 0.0,
                        "impuesto_porcentaje": 0.0,
                    },
                    {
                        "tipo_item": "SERVICIO",
                        "descripcion": "Corte y biselado a medida",
                        "quantity": 1,
                        "precio_unitario": 125.0,
                        "descuento": 0.0,
                        "impuesto_porcentaje": 0.0,
                    },
                ]
            ),
            "emitir_factura": "true",
            "serie": "W",
            "metodo_pago": "EFECTIVO",
        },
    )
    assert web_mixed.status_code == 200
    assert "W-000001" in web_mixed.text
    assert "Q425.00" in web_mixed.text

    # Modal de factura muestra etiqueta Servicio
    latest_sale = client.get("/api/v1/sales", headers=admin_headers).json()[0]
    inv_modal = client.get(f"/sales/invoices/{latest_sale['factura']['id']}")
    assert inv_modal.status_code == 200
    assert "Corte y biselado a medida" in inv_modal.text
    assert "Servicio" in inv_modal.text


def test_sales_import_pending_exits_and_invoices_module(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    p_m2_id, _p_und_id = _seed_product_with_stock(client, admin_headers)

    # Registrar 2 salidas previas (cortes distintos del mismo producto en m²): stock 20.48 - 1.76 - 2.00 = 16.72
    s1 = client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": p_m2_id,
            "alto": 2.2,
            "ancho": 0.8,
            "warehouse": "Principal",
            "notes": "Corte cocina",
        },
    )
    assert s1.status_code == 201
    s2 = client.post(
        "/api/v1/movements",
        headers=admin_headers,
        json={
            "type": "Salida",
            "product_id": p_m2_id,
            "alto": 2.0,
            "ancho": 1.0,
            "warehouse": "Principal",
            "notes": "Corte baño",
        },
    )
    assert s2.status_code == 201
    exit1_id = s1.json()["id"]
    exit2_id = s2.json()["id"]

    stock_before_sale = client.get(
        f"/api/v1/products/{p_m2_id}", headers=admin_headers
    ).json()["stock_actual"]
    assert round(stock_before_sale, 2) == 16.72

    # 1. Ambas salidas aparecen como pendientes de venta
    pending = client.get("/api/v1/sales/pending-exits", headers=admin_headers).json()
    pending_ids = {row["id"] for row in pending}
    assert {exit1_id, exit2_id}.issubset(pending_ids)

    # 2. Crear orden de venta llamando ambas salidas (mismo producto en líneas separadas) + 1 servicio
    sale_resp = client.post(
        "/api/v1/sales",
        headers=admin_headers,
        json={
            "items": [
                {
                    "tipo_item": "PRODUCTO",
                    "kardex_id": exit1_id,
                    "precio_unitario": 700.0,
                    "impuesto_porcentaje": 12.0,
                },
                {
                    "tipo_item": "PRODUCTO",
                    "kardex_id": exit2_id,
                    "precio_unitario": 700.0,
                    "impuesto_porcentaje": 12.0,
                },
                {
                    "tipo_item": "SERVICIO",
                    "descripcion": "Instalación de cortes",
                    "quantity": 1,
                    "precio_unitario": 350.0,
                    "impuesto_porcentaje": 12.0,
                },
            ],
            "emitir_factura": True,
            "serie": "F",
            "metodo_pago": "TRANSFERENCIA",
            "marcar_pagada": False,
        },
    )
    assert sale_resp.status_code == 201
    sale_data = sale_resp.json()
    assert len(sale_data["detalles"]) == 3
    assert sale_data["detalles"][0]["kardex_id"] == exit1_id
    assert sale_data["detalles"][1]["kardex_id"] == exit2_id
    assert "2.2m" in sale_data["detalles"][0]["product_name"]
    assert sale_data["factura"] is not None
    assert len(sale_data["factura"]["detalles"]) == 3

    # Stock NO se descuenta dos veces (se mantiene en 16.72 m²)
    stock_after_sale = client.get(
        f"/api/v1/products/{p_m2_id}", headers=admin_headers
    ).json()["stock_actual"]
    assert round(stock_after_sale, 2) == 16.72

    # Ya no aparecen en salidas pendientes y no pueden volver a vincularse
    pending_after = client.get("/api/v1/sales/pending-exits", headers=admin_headers).json()
    assert exit1_id not in {row["id"] for row in pending_after}
    assert exit2_id not in {row["id"] for row in pending_after}

    dup_exit_sale = client.post(
        "/api/v1/sales",
        headers=admin_headers,
        json={"items": [{"tipo_item": "PRODUCTO", "kardex_id": exit1_id, "precio_unitario": 700.0}]},
    )
    assert dup_exit_sale.status_code == 422

    # 3. Módulo de Facturas (API + Web) y PDF
    invoices_api = client.get("/api/v1/sales/invoices", headers=admin_headers)
    assert invoices_api.status_code == 200
    assert any(inv["numero_factura"] == "000001" and inv["serie"] == "F" for inv in invoices_api.json())

    client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    inv_page = client.get("/sales/invoices")
    assert inv_page.status_code == 200
    assert "Facturas Emitidas" in inv_page.text
    assert "F-000001" in inv_page.text

    pay_from_table = client.post(f"/sales/invoices/{sale_data['factura']['id']}/pay?from_table=1")
    assert pay_from_table.status_code == 200
    assert "PAGADA" in pay_from_table.text

    # El historial muestra insignia 'En Venta' para la salida vinculada
    search_table = client.get("/search/table?movement_type=Salida")
    assert search_table.status_code == 200
    assert "En Venta" in search_table.text

    # 4. Anular la venta desvincula las salidas sin inflar stock
    cancel_resp = client.post(
        f"/api/v1/sales/{sale_data['id']}/cancel",
        headers=admin_headers,
    )
    assert cancel_resp.status_code == 200
    stock_after_cancel = client.get(
        f"/api/v1/products/{p_m2_id}", headers=admin_headers
    ).json()["stock_actual"]
    assert round(stock_after_cancel, 2) == 16.72

    pending_restored = client.get("/api/v1/sales/pending-exits", headers=admin_headers).json()
    assert {exit1_id, exit2_id}.issubset({row["id"] for row in pending_restored})
