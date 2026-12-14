from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inventory import Persona, Role, Usuario
from app.services.user_service import find_user_by_email_or_username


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
    assert me_resp.json()["name"] == "Administrador Principal"


def test_login_invalid_credentials(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@daymstock.com", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_legacy_plaintext_password_auto_upgrades_to_argon2(
    client: TestClient, db_session: Session
) -> None:
    emp_role = db_session.scalar(select(Role).where(Role.nombre == "Empleado"))
    assert emp_role is not None
    persona = Persona(
        tipo_persona="NATURAL",
        tipo_documento="INTERNO",
        numero_documento="LEG-0001",
        nombres="Legacy",
        apellidos="User",
        email="legacy@daymstock.com",
    )
    db_session.add(persona)
    db_session.flush()

    legacy_user = Usuario(
        persona_id=persona.id,
        rol_id=emp_role.id,
        username="legacy",
        password_hash="legacy-plain-password",
        must_change_password=False,
    )
    db_session.add(legacy_user)
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "legacy@daymstock.com", "password": "legacy-plain-password"},
    )
    assert resp.status_code == 200

    db_session.expire_all()
    refreshed = find_user_by_email_or_username(db_session, "legacy@daymstock.com")
    assert refreshed is not None
    assert refreshed.password_hash.startswith("$argon2")
