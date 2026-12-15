from fastapi.testclient import TestClient


def test_unauthenticated_redirects_to_login(client: TestClient) -> None:
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/login"


def test_web_login_and_pages_navigation(client: TestClient) -> None:
    login_resp = client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["location"] == "/"

    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "Bienvenido" in home_resp.text
    assert 'id="mobile-bottom-nav"' in home_resp.text
    assert 'id="sidebar-ventas-submenu"' in home_resp.text
    assert 'href="/sales"' in home_resp.text
    assert 'href="/sales/invoices"' in home_resp.text
    assert 'href="/catalog"' in home_resp.text
    assert 'href="/dashboard"' not in home_resp.text
    assert "Dashboard" not in home_resp.text
    assert 'href="/reports"' in home_resp.text
    assert 'href="/admin"' in home_resp.text
    assert "API Docs" not in home_resp.text
    assert 'href="/docs"' not in home_resp.text

    assert client.get("/dashboard").status_code == 404

    for route in ["/catalog", "/sales", "/sales/invoices", "/movements", "/search", "/reports", "/admin"]:
        page_resp = client.get(route)
        assert page_resp.status_code == 200, f"Falló ruta {route}"
        assert "data-datatable" in page_resp.text, f"Falta data-datatable en {route}"
        assert "Show filters" in page_resp.text, f"Falta Show filters en {route}"
        assert "Hide columns" in page_resp.text, f"Falta Hide columns en {route}"
        assert 'placeholder="Search..."' in page_resp.text, f"Falta Search en {route}"
        assert "Rows per page:" in page_resp.text, f"Falta Rows per page en {route}"
        assert 'href="/dashboard"' not in page_resp.text, f"Enlace /dashboard no debe aparecer en {route}"
        assert "API Docs" not in page_resp.text, f"API Docs no debe aparecer en {route}"
        assert 'href="/docs"' not in page_resp.text, f"Enlace /docs no debe aparecer en {route}"
        assert "/static/js/data-table.js" in page_resp.text

    # Archivo estático JS de tablas
    js_resp = client.get("/static/js/data-table.js")
    assert js_resp.status_code == 200
    assert "DaymDataTables" in js_resp.text

    # Parcial HTMX de búsqueda y reportes
    search_page_resp = client.get("/search")
    assert search_page_resp.status_code == 200
    assert 'hx-trigger="submit,' in search_page_resp.text

    for mov_type in ["Todos", "Ingreso", "Salida"]:
        partial_resp = client.get(f"/search/table?movement_type={mov_type}")
        assert partial_resp.status_code == 200
        assert "<table" in partial_resp.text
        assert "Show filters" in partial_resp.text
        assert "Rows per page:" in partial_resp.text

    report_partial = client.get("/reports/results?tab=Diferencia&show_all=true")
    assert report_partial.status_code == 200
    assert "Hide columns" in report_partial.text
    assert "Rows per page:" in report_partial.text


def test_web_non_admin_blocked_from_admin_and_reports(client: TestClient) -> None:
    client.post(
        "/login",
        data={"email": "empleado@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "Bienvenido" in home_resp.text
    assert 'id="mobile-bottom-nav"' in home_resp.text
    assert 'href="/catalog"' in home_resp.text
    assert 'href="/dashboard"' not in home_resp.text
    assert 'href="/reports"' not in home_resp.text
    assert 'href="/admin"' not in home_resp.text
    assert "API Docs" not in home_resp.text

    assert client.get("/dashboard").status_code == 404
    assert client.get("/reports").status_code == 403
    assert client.get("/admin").status_code == 403


def test_encargado_role_permissions(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    # Admin crea usuario con rol Encargado y obtiene clave temporal para activarlo
    created = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "name": "Encargado Bodega",
            "email": "encargado@daymstock.com",
            "role": "Encargado",
        },
    )
    assert created.status_code == 201
    assert created.json()["role"] == "Encargado"

    reset_tok = client.post(
        f"/api/v1/users/{created.json()['id']}/reset-token",
        headers=admin_headers,
        json={"send_email": False},
    )
    assert reset_tok.status_code == 200
    tmp_token = reset_tok.json()["token"]

    reset_login = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "encargado@daymstock.com", "token": tmp_token},
    )
    assert reset_login.status_code == 200
    tmp_headers = {"Authorization": f"Bearer {reset_login.json()['access_token']}"}
    assert (
        client.post(
            "/api/v1/auth/change-password",
            headers=tmp_headers,
            json={"new_password": "encargado-pass-123"},
        ).status_code
        == 200
    )

    enc_login = client.post(
        "/api/v1/auth/login",
        json={"email": "encargado@daymstock.com", "password": "encargado-pass-123"},
    )
    assert enc_login.status_code == 200
    enc_headers = {"Authorization": f"Bearer {enc_login.json()['access_token']}"}

    # 1. API: Encargado tiene acceso total a dashboard(con valores), catálogo, movimientos, ventas y reportes
    dash = client.get("/api/v1/dashboard", headers=enc_headers)
    assert dash.status_code == 200
    assert dash.json()["total_value"] is not None

    prod_resp = client.post(
        "/api/v1/products",
        headers=enc_headers,
        json={"sku": "ENC-001", "nombre": "Mármol Encargado", "precio_venta": 500.0},
    )
    assert prod_resp.status_code == 201
    prod_id = prod_resp.json()["id"]
    assert (
        client.put(
            f"/api/v1/products/{prod_id}",
            headers=enc_headers,
            json={"nombre": "Mármol Encargado Edit"},
        ).status_code
        == 200
    )

    mov_resp = client.post(
        "/api/v1/movements",
        headers=enc_headers,
        json={
            "type": "Ingreso",
            "product_id": prod_id,
            "quantity": 10,
            "warehouse": "Principal",
            "cost": 200.0,
        },
    )
    assert mov_resp.status_code == 201
    mov_id = mov_resp.json()["id"]
    assert (
        client.put(
            f"/api/v1/movements/{mov_id}",
            headers=enc_headers,
            json={"quantity": 12},
        ).status_code
        == 200
    )

    sale_resp = client.post(
        "/api/v1/sales",
        headers=enc_headers,
        json={"items": [{"product_id": prod_id, "quantity": 2}], "emitir_factura": True},
    )
    assert sale_resp.status_code == 201
    sale_id = sale_resp.json()["id"]
    assert client.post(f"/api/v1/sales/{sale_id}/cancel", headers=enc_headers).status_code == 200

    assert (
        client.get("/api/v1/reports?tab=Diferencia&show_all=true", headers=enc_headers).status_code
        == 200
    )
    assert (
        client.get("/api/v1/reports/export/pdf?show_all=true", headers=enc_headers).status_code
        == 200
    )

    # Crear producto y movimiento independientes para probar eliminación por Encargado
    prod2 = client.post(
        "/api/v1/products",
        headers=enc_headers,
        json={"sku": "ENC-DEL-01", "nombre": "Producto Borrable", "precio_venta": 100.0},
    ).json()
    mov2 = client.post(
        "/api/v1/movements",
        headers=enc_headers,
        json={
            "type": "Ingreso",
            "product_id": prod2["id"],
            "quantity": 5,
            "warehouse": "Principal",
            "cost": 50.0,
        },
    ).json()
    assert client.delete(f"/api/v1/movements/{mov2['id']}", headers=enc_headers).status_code == 204
    assert (
        client.delete(f"/api/v1/products/{prod2['id']}?force=true", headers=enc_headers).status_code
        == 204
    )

    # 2. API: Encargado NO puede listar, crear, editar, eliminar ni resetear usuarios
    assert client.get("/api/v1/users", headers=enc_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            headers=enc_headers,
            json={"name": "Otro", "email": "otro@daymstock.com", "role": "Empleado"},
        ).status_code
        == 403
    )
    assert (
        client.put("/api/v1/users/1", headers=enc_headers, json={"name": "Hack"}).status_code
        == 403
    )
    assert client.delete("/api/v1/users/1", headers=enc_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/users/1/reset-token",
            headers=enc_headers,
            json={"send_email": False},
        ).status_code
        == 403
    )

    # 3. Web: Encargado ve reportes/catálogo/ventas pero NO administración de usuarios
    client.post(
        "/login",
        data={"email": "encargado@daymstock.com", "password": "encargado-pass-123"},
        follow_redirects=False,
    )
    home = client.get("/")
    assert home.status_code == 200
    assert 'href="/reports"' in home.text
    assert 'href="/sales"' in home.text
    assert 'href="/admin"' not in home.text

    cat = client.get("/catalog")
    assert cat.status_code == 200
    assert "Nuevo Producto" in cat.text
    assert client.get("/reports").status_code == 200
    assert client.get("/sales").status_code == 200
    assert client.get("/admin").status_code == 403
    assert (
        client.post(
            "/admin/users",
            data={"name": "X", "email": "x@daymstock.com", "role": "Lector"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/admin/users/1/edit",
            data={"name": "X", "email": "x@daymstock.com", "role": "Lector"},
        ).status_code
        == 403
    )
    assert client.delete("/admin/users/1").status_code == 403
    assert client.post("/admin/users/1/reset-token").status_code == 403
