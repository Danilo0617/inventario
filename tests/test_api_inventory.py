from fastapi.testclient import TestClient


def test_product_crud_and_stock_movements(
    client: TestClient,
    admin_headers: dict[str, str],
    employee_headers: dict[str, str],
) -> None:
    # 1. Crear producto (Admon)
    create_resp = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "MAR-001",
            "name": "Mármol Carrara",
            "type": "Plancha",
            "min_quantity": 5,
            "max_quantity": 50,
            "height": 2.4,
            "width": 1.2,
        },
    )
    assert create_resp.status_code == 201
    prod = create_resp.json()
    prod_id = prod["id"]
    assert prod["quantity"] == 0
    assert prod["status"] == "Bajo"
    assert round(prod["area"], 2) == 2.88

    # 2. Registrar Ingreso (Empleado) -> actualiza stock y costo del producto
    in_resp = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Ingreso",
            "product_id": prod_id,
            "quantity": 10,
            "warehouse": "Principal",
            "cost": 450.0,
            "notes": "Lote inicial",
        },
    )
    assert in_resp.status_code == 201

    prod_after_in = client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()
    assert prod_after_in["quantity"] == 10
    assert prod_after_in["cost"] == 450.0
    assert prod_after_in["status"] == "Medio"

    # 3. Registrar Salida parcial y movimiento Por Medida con quantity=0
    out_resp = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Salida",
            "product_id": prod_id,
            "quantity": 3,
            "warehouse": "Showroom",
        },
    )
    assert out_resp.status_code == 201

    measure_resp = client.post(
        "/api/v1/movements",
        headers=employee_headers,
        json={
            "type": "Salida",
            "product_id": prod_id,
            "quantity": 0,
            "height": 1.5,
            "width": 0.8,
            "warehouse": "Principal",
        },
    )
    assert measure_resp.status_code == 201

    prod_after_out = client.get(f"/api/v1/products/{prod_id}", headers=admin_headers).json()
    assert prod_after_out["quantity"] == 7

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
            json={"code": "X-1", "name": "Test", "type": "Unidad"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/users", headers=employee_headers).status_code == 403
    assert (
        client.get("/api/v1/reports?show_all=true", headers=employee_headers).status_code
        == 403
    )

    # Admin crea producto Unidad para probar bloqueo de Lector
    prod_id = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={"code": "UNI-1", "name": "Pegamento", "type": "Unidad"},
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
