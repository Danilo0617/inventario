from fastapi.testclient import TestClient


def test_product_crud_and_stock_movements(
    client: TestClient,
    admin_headers: dict[str, str],
    employee_headers: dict[str, str],
) -> None:
    # 0. Consultar opciones iniciales (categorías, unidades, almacenes)
    opts = client.get("/api/v1/products/options", headers=admin_headers).json()
    cat_codes = {c["codigo"] for c in opts["categorias"]}
    assert {"MAR", "CUA", "GRA", "MON", "LAV", "SAN", "GRI", "TIN", "ACC", "REV", "INS"}.issubset(cat_codes)
    assert len(opts["unidades_medida"]) >= 1
    assert len(opts["almacenes"]) >= 1

    m2_unit = next(u for u in opts["unidades_medida"] if u["es_medida"])
    und_unit = next(u for u in opts["unidades_medida"] if not u["es_medida"])

    # 1. Crear producto con unidad m² y medidas base 2.4m x 1.2m (Admon)
    create_resp = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "sku": "MAR-001",
            "nombre": "Mármol Carrara",
            "unidad_medida_id": m2_unit["id"],
            "alto": 2.4,
            "ancho": 1.2,
            "stock_minimo": 5,
            "stock_maximo": 50,
            "costo_unitario": 400.0,
            "precio_venta": 650.0,
        },
    )
    assert create_resp.status_code == 201
    prod = create_resp.json()
    prod_id = prod["id"]
    assert prod["es_medida"] is True
    assert round(prod["area"], 2) == 2.88
    assert prod["stock_actual"] == 0
    assert prod["status"] == "Bajo"

    # 2. Registrar Ingreso por medidas (2.4 x 1.2 x 4 = 11.52 m²)
    in_resp = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Ingreso",
            "product_id": prod_id,
            "alto": 2.4,
            "ancho": 1.2,
            "piezas": 4,
            "warehouse": "Principal",
            "cost": 450.0,
            "notes": "4 planchas",
        },
    )
    assert in_resp.status_code == 201
    in_data = in_resp.json()
    assert round(in_data["quantity"], 2) == 11.52
    assert round(in_data["area"], 2) == 11.52
    assert round(in_data["stock_after"], 2) == 11.52

    prod_after_in = client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()
    assert round(prod_after_in["stock_actual"], 2) == 11.52
    assert prod_after_in["costo_unitario"] == 450.0
    assert prod_after_in["status"] == "Medio"

    # 3. Registrar Salida por medida (corte 1.0 x 0.5 = 0.50 m²)
    out_resp = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Salida",
            "product_id": prod_id,
            "alto": 1.0,
            "ancho": 0.5,
            "warehouse": "Principal",
        },
    )
    assert out_resp.status_code == 201
    assert round(out_resp.json()["stock_after"], 2) == 11.02

    # Salida superior al stock del almacén debe rechazarse (422)
    over_out = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Salida",
            "product_id": prod_id,
            "quantity": 99,
            "warehouse": "Principal",
        },
    )
    assert over_out.status_code == 422

    # Producto de unidad normal (no m²) debe rechazar envío de alto/ancho (422)
    unit_prod = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={"sku": "PEG-01", "nombre": "Pegamento", "unidad_medida_id": und_unit["id"]},
    ).json()
    bad_measure = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Ingreso",
            "product_id": unit_prod["id"],
            "alto": 1.0,
            "ancho": 1.0,
            "warehouse": "Principal",
        },
    )
    assert bad_measure.status_code == 422

    # 4. Intentar eliminar producto con movimientos sin force=true -> 409
    del_conflict = client.delete(f"/api/v1/products/{prod_id}", headers=admin_headers)
    assert del_conflict.status_code == 409

    # 5. Eliminar con force=true -> 204
    del_force = client.delete(
        f"/api/v1/products/{prod_id}?force=true", headers=admin_headers
    )
    assert del_force.status_code == 204


def test_rbac_permissions(
    client: TestClient,
    admin_headers: dict[str, str],
    employee_headers: dict[str, str],
    reader_headers: dict[str, str],
) -> None:
    # Empleado no puede crear productos ni administrar usuarios ni ver reportes
    assert (
        client.post(
            "/api/v1/products",
            headers=employee_headers,
            json={"sku": "X-1", "nombre": "Test"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/users", headers=employee_headers).status_code == 403
    assert (
        client.get("/api/v1/reports?show_all=true", headers=employee_headers).status_code
        == 403
    )

    # Admin crea producto para probar bloqueo de Lector
    prod_id = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={"sku": "UNI-1", "nombre": "Pegamento"},
    ).json()["id"]

    # Lector no puede registrar movimientos
    assert (
        client.post(
            "/api/v1/movements",
            headers=reader_headers,
            json={
                "type": "Ingreso",
                "product_id": prod_id,
                "quantity": 5,
                "warehouse": "Principal",
            },
        ).status_code
        == 403
    )

    # Dashboard oculta total_value a no administradores
    dash_emp = client.get("/api/v1/dashboard", headers=employee_headers).json()
    dash_adm = client.get("/api/v1/dashboard", headers=admin_headers).json()
    assert dash_emp["total_value"] is None
    assert dash_adm["total_value"] == 0.0
