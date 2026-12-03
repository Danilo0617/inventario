from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inventory import AppUser


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] in {"sqlite", "postgresql"}


def test_login_success_and_me(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@daymstock.com", "password": "123456"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "admin@daymstock.com"
    assert data["user"]["role"] == "Admon"

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["name"] == "Admin Principal"


def test_login_invalid_credentials(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@daymstock.com", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_legacy_plaintext_password_auto_upgrades_to_argon2(
    client: TestClient, db_session: Session
) -> None:
    legacy_user = AppUser(
        name="Legacy User",
        email="legacy@daymstock.com",
        password="legacy-plain-password",
        role="Empleado",
    )
    db_session.add(legacy_user)
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "legacy@daymstock.com", "password": "legacy-plain-password"},
    )
    assert resp.status_code == 200

    db_session.expire_all()
    refreshed = db_session.scalar(
        select(AppUser).where(AppUser.email == "legacy@daymstock.com")
    )
    assert refreshed is not None
    assert refreshed.password.startswith("$argon2")
