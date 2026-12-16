from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.inventory import Usuario
from app.services import password_reset_service, user_service
from app.services.password_reset_service import create_reset_token_for_user
from app.services.user_service import find_user_by_email_or_username


def _enable_supabase_env(monkeypatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb_publishable_demo")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_demo")
    get_settings.cache_clear()


def test_supabase_auth_login_migration_provisioning_and_bearer_token(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    _enable_supabase_env(monkeypatch)

    admin_uuid = "11111111-1111-1111-1111-111111111111"
    emp_uuid = "22222222-2222-2222-2222-222222222222"
    new_uuid = "33333333-3333-3333-3333-333333333333"
    created_calls: list[dict] = []

    def fake_sign_in(email: str, password: str):
        if email == "admin@daymstock.com" and password == "123456":
            return {
                "access_token": "supa-admin-jwt",
                "user": {"id": admin_uuid, "email": "admin@daymstock.com"},
            }
        if email == "nuevo-auth@daymstock.com" and password == "secret-pass":
            return {
                "access_token": "supa-new-jwt",
                "user": {
                    "id": new_uuid,
                    "email": "nuevo-auth@daymstock.com",
                    "user_metadata": {"name": "Nuevo Supabase", "role": "Empleado"},
                },
            }
        return None

    def fake_get_user(access_token: str):
        if access_token == "supa-admin-jwt":
            return {"id": admin_uuid, "email": "admin@daymstock.com"}
        return None

    def fake_find_by_email(_email: str):
        return None

    def fake_create_user(email: str, password: str, name: str, role: str, email_confirm: bool = True):
        created_calls.append(
            {"email": email, "password": password, "name": name, "role": role}
        )
        return {"id": emp_uuid, "email": email}

    monkeypatch.setattr(user_service, "sign_in_with_password", fake_sign_in)
    monkeypatch.setattr(
        "app.core.security.get_user_from_access_token",
        fake_get_user,
    )
    monkeypatch.setattr(user_service, "admin_find_user_by_email", fake_find_by_email)
    monkeypatch.setattr(user_service, "admin_create_user", fake_create_user)

    # 1. Login exitoso contra Supabase Auth enlaza auth_user_id en public.usuarios
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@daymstock.com", "password": "123456"},
    )
    assert login_resp.status_code == 200
    admin_local = find_user_by_email_or_username(db_session, "admin@daymstock.com")
    assert admin_local is not None
    assert admin_local.auth_user_id == admin_uuid
    assert admin_local.password_hash == "SUPABASE_AUTH"

    # 2. Access Token emitido directamente por Supabase Auth funciona en /auth/me
    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer supa-admin-jwt"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "admin@daymstock.com"

    # 3. Usuario previo en public.usuarios sin auth_user_id migra automáticamente al primer login
    emp_login = client.post(
        "/api/v1/auth/login",
        json={"email": "empleado@daymstock.com", "password": "123456"},
    )
    assert emp_login.status_code == 200
    assert len(created_calls) == 1
    assert created_calls[0]["email"] == "empleado@daymstock.com"
    emp_local = find_user_by_email_or_username(db_session, "empleado@daymstock.com")
    assert emp_local is not None
    assert emp_local.auth_user_id == emp_uuid

    # 4. Usuario que solo existe en auth.users se provisiona automáticamente en public.usuarios
    prov_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "nuevo-auth@daymstock.com", "password": "secret-pass"},
    )
    assert prov_resp.status_code == 200
    assert prov_resp.json()["user"]["role"] == "Empleado"
    assert db_session.scalar(select(Usuario).where(Usuario.auth_user_id == new_uuid)) is not None


def test_supabase_auth_admin_user_lifecycle_and_password_reset(
    client: TestClient,
    admin_headers: dict[str, str],
    db_session: Session,
    monkeypatch,
) -> None:
    _enable_supabase_env(monkeypatch)

    created_uid = "44444444-4444-4444-4444-444444444444"
    calls: list[tuple[str, str]] = []

    monkeypatch.setattr(user_service, "admin_find_user_by_email", lambda _e: None)
    monkeypatch.setattr(password_reset_service, "admin_find_user_by_email", lambda _e: None)

    def fake_create(email: str, password: str, name: str, role: str, email_confirm: bool = True):
        calls.append(("create", email))
        return {"id": created_uid, "email": email}

    def fake_update(auth_user_id: str, **kwargs):
        calls.append(("update", f"{auth_user_id}:{sorted(kwargs.keys())}"))
        return {"id": auth_user_id}

    def fake_delete(auth_user_id: str):
        calls.append(("delete", auth_user_id))

    monkeypatch.setattr(user_service, "admin_create_user", fake_create)
    monkeypatch.setattr(user_service, "admin_update_user", fake_update)
    monkeypatch.setattr(user_service, "admin_delete_user", fake_delete)
    monkeypatch.setattr(password_reset_service, "admin_update_user", fake_update)

    # 1. Crear usuario desde /api/v1/users crea también en auth.users
    c_resp = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"name": "Carlos Ruiz", "email": "carlos@daymstock.com", "role": "Empleado"},
    )
    assert c_resp.status_code == 201
    uid = c_resp.json()["id"]
    local = db_session.get(Usuario, uid)
    assert local is not None
    assert local.auth_user_id == created_uid

    # 2. Cambiar contraseña vía clave temporal actualiza password en auth.users
    raw_token, _rec = create_reset_token_for_user(db_session, local)
    r_login = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "carlos@daymstock.com", "token": raw_token},
    ).json()
    temp_headers = {"Authorization": f"Bearer {r_login['access_token']}"}
    ch_resp = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"new_password": "nueva-clave-supabase"},
    )
    assert ch_resp.status_code == 200

    # 3. Editar usuario sincroniza cambios en auth.users
    u_resp = client.put(
        f"/api/v1/users/{uid}",
        headers=admin_headers,
        json={"name": "Carlos R.", "role": "Lector"},
    )
    assert u_resp.status_code == 200

    # 4. Eliminar usuario borra también en auth.users
    d_resp = client.delete(f"/api/v1/users/{uid}", headers=admin_headers)
    assert d_resp.status_code == 204

    assert ("create", "carlos@daymstock.com") in calls
    assert ("delete", created_uid) in calls


def test_supabase_password_recovery_email_and_callback(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    _enable_supabase_env(monkeypatch)

    emp_uid = "55555555-5555-5555-5555-555555555555"
    recovery_calls: list[tuple[str, str | None]] = []
    updated_passwords: list[tuple[str, str | None]] = []

    monkeypatch.setattr(password_reset_service, "admin_find_user_by_email", lambda _e: None)
    monkeypatch.setattr(
        password_reset_service,
        "admin_create_user",
        lambda email, password, name, role, email_confirm=True: {
            "id": emp_uid,
            "email": email,
        },
    )
    monkeypatch.setattr(
        password_reset_service,
        "send_password_recovery_email",
        lambda email, redirect_to=None: recovery_calls.append((email, redirect_to)),
    )
    monkeypatch.setattr(
        password_reset_service,
        "get_user_from_access_token",
        lambda token: (
            {"id": emp_uid, "email": "empleado@daymstock.com"}
            if token == "sb-recovery-access-token"
            else None
        ),
    )

    def fake_admin_update(auth_user_id: str, **kwargs):
        updated_passwords.append((auth_user_id, kwargs.get("password")))
        return {"id": auth_user_id}

    monkeypatch.setattr(password_reset_service, "admin_update_user", fake_admin_update)

    # 1. Solicitar recuperación web -> llama a Supabase Auth /recover
    forgot_web = client.post(
        "/forgot-password",
        data={"email": "empleado@daymstock.com"},
    )
    assert forgot_web.status_code == 200
    assert "Supabase Auth" in forgot_web.text
    assert "Revisa tu bandeja de entrada" in forgot_web.text
    assert len(recovery_calls) == 1
    assert recovery_calls[0][0] == "empleado@daymstock.com"
    assert recovery_calls[0][1] is not None
    assert recovery_calls[0][1].endswith("/auth/supabase-recovery")

    # 2. Callback con token inválido retorna 400
    bad_cb = client.post(
        "/auth/supabase-recovery",
        data={"access_token": "token-invalido"},
        follow_redirects=False,
    )
    assert bad_cb.status_code == 400
    assert "inválido" in bad_cb.text

    # 3. Callback con access_token válido autentica y redirige a /change-password
    ok_cb = client.post(
        "/auth/supabase-recovery",
        data={"access_token": "sb-recovery-access-token"},
        follow_redirects=False,
    )
    assert ok_cb.status_code == 302
    assert ok_cb.headers["location"] == "/change-password"

    emp_user = find_user_by_email_or_username(db_session, "empleado@daymstock.com")
    assert emp_user is not None
    db_session.refresh(emp_user)
    assert emp_user.must_change_password is True
    assert emp_user.auth_user_id == emp_uid

    # 4. Usuario cambia contraseña -> actualiza password en auth.users y desbloquea app
    ch_resp = client.post(
        "/change-password",
        data={
            "new_password": "nueva-clave-por-correo",
            "confirm_password": "nueva-clave-por-correo",
        },
        follow_redirects=False,
    )
    assert ch_resp.status_code == 302
    assert ch_resp.headers["location"] == "/"
    assert (emp_uid, "nueva-clave-por-correo") in updated_passwords

    # 5. API /api/v1/auth/forgot-password también envía vía Supabase Auth
    forgot_api = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "empleado@daymstock.com"},
    )
    assert forgot_api.status_code == 200
    assert forgot_api.json()["email_sent"] is True
    assert forgot_api.json()["dev_token"] is None
    assert len(recovery_calls) == 2
