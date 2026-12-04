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
    assert 'href="/catalog"' in home_resp.text
    assert 'href="/dashboard"' not in home_resp.text
    assert "Dashboard" not in home_resp.text
    assert 'href="/reports"' in home_resp.text
    assert 'href="/admin"' in home_resp.text
    assert "API Docs" not in home_resp.text
    assert 'href="/docs"' not in home_resp.text

    assert client.get("/dashboard").status_code == 404

    for route in ["/catalog", "/movements", "/search", "/reports", "/admin"]:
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
    partial_resp = client.get("/search/table?movement_type=Todos")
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
    assert 'href="/catalog"' in home_resp.text
    assert 'href="/dashboard"' not in home_resp.text
    assert 'href="/reports"' not in home_resp.text
    assert 'href="/admin"' not in home_resp.text
    assert "API Docs" not in home_resp.text

    assert client.get("/dashboard").status_code == 404
    assert client.get("/reports").status_code == 403
    assert client.get("/admin").status_code == 403
