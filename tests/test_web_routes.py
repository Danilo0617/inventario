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

    for route in ["/", "/catalog", "/movements", "/search", "/reports", "/admin"]:
        page_resp = client.get(route)
        assert page_resp.status_code == 200, f"Falló ruta {route}"

    # Parcial HTMX de búsqueda
    partial_resp = client.get("/search/table?movement_type=Todos")
    assert partial_resp.status_code == 200
    assert "<table" in partial_resp.text


def test_web_non_admin_blocked_from_admin_and_reports(client: TestClient) -> None:
    client.post(
        "/login",
        data={"email": "empleado@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    assert client.get("/reports").status_code == 403
    assert client.get("/admin").status_code == 403
