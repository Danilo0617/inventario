from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.core.database import ensure_schema_columns
from app.models.inventory import PasswordResetToken
from app.services.email_service import build_reset_email_html
from app.services.password_reset_service import (
    create_reset_token_for_user,
    hash_reset_token,
)
from app.services.user_service import find_user_by_email_or_username


def test_forgot_password_reset_login_and_forced_password_change_api(
    client: TestClient, db_session: Session
) -> None:
    # 1. Solicitar token temporal en modo desarrollo (sin SMTP)
    forgot_resp = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "empleado@daymstock.com"},
    )
    assert forgot_resp.status_code == 200
    forgot_data = forgot_resp.json()
    assert forgot_data["dev_token"] is not None
    raw_token = forgot_data["dev_token"]

    # 2. Ingresar usando el token temporal (soporta formato sin guiones y minúsculas)
    clean_token = raw_token.replace("-", "").lower()
    reset_resp = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "empleado@daymstock.com", "token": clean_token},
    )
    assert reset_resp.status_code == 200
    reset_data = reset_resp.json()
    assert reset_data["user"]["must_change_password"] is True
    temp_headers = {"Authorization": f"Bearer {reset_data['access_token']}"}

    # 3. Reutilizar el mismo token debe fallar
    reuse_resp = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "empleado@daymstock.com", "token": raw_token},
    )
    assert reuse_resp.status_code == 400

    # 4. Usuario con must_change_password=True está bloqueado de otros endpoints API
    assert client.get("/api/v1/products", headers=temp_headers).status_code == 403
    assert client.get("/api/v1/dashboard", headers=temp_headers).status_code == 403
    # Pero sí puede consultar /auth/me y cambiar su contraseña
    me_resp = client.get("/api/v1/auth/me", headers=temp_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["must_change_password"] is True

    # 5. Cambiar contraseña dentro de la plataforma
    change_resp = client.post(
        "/api/v1/auth/change-password",
        headers=temp_headers,
        json={"new_password": "nueva-clave-segura"},
    )
    assert change_resp.status_code == 200

    # 6. Ahora sí tiene acceso normal y puede iniciar sesión con su nueva clave
    assert client.get("/api/v1/dashboard", headers=temp_headers).status_code == 200
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "empleado@daymstock.com", "password": "nueva-clave-segura"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["must_change_password"] is False


def test_expired_reset_token_rejected(client: TestClient, db_session: Session) -> None:
    user = find_user_by_email_or_username(db_session, "lector@daymstock.com")
    assert user is not None

    raw_token, record = create_reset_token_for_user(db_session, user)
    record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.add(record)
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "lector@daymstock.com", "token": raw_token},
    )
    assert resp.status_code == 400


def test_admin_can_generate_reset_token_for_user_api(
    client: TestClient,
    admin_headers: dict[str, str],
    employee_headers: dict[str, str],
    db_session: Session,
) -> None:
    target = find_user_by_email_or_username(db_session, "lector@daymstock.com")
    assert target is not None

    # Empleado no puede generar claves temporales
    forbidden = client.post(
        f"/api/v1/users/{target.id}/reset-token",
        headers=employee_headers,
        json={"send_email": False},
    )
    assert forbidden.status_code == 403

    # Administrador sí puede generar la clave temporal
    ok = client.post(
        f"/api/v1/users/{target.id}/reset-token",
        headers=admin_headers,
        json={"send_email": False},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["email"] == "lector@daymstock.com"
    assert len(data["token"]) >= 12
    assert "/reset-password?" in data["reset_url"]

    stored = db_session.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == target.id,
            PasswordResetToken.token_hash == hash_reset_token(data["token"]),
        )
    )
    assert stored is not None

    # El usuario puede iniciar sesión con esa clave generada por el Admon
    login_resp = client.post(
        "/api/v1/auth/reset-login",
        json={"email": "lector@daymstock.com", "token": data["token"]},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["must_change_password"] is True


def test_web_forgot_reset_and_forced_change_password_flow(
    client: TestClient,
) -> None:
    # 1. Páginas públicas disponibles
    assert client.get("/forgot-password").status_code == 200
    assert client.get("/reset-password").status_code == 200

    # 2. Solicitar clave desde formulario web -> muestra box para pegar clave sin pedir correo de nuevo
    forgot_resp = client.post(
        "/forgot-password",
        data={"email": "empleado@daymstock.com"},
    )
    assert forgot_resp.status_code == 200
    assert "Modo desarrollo" in forgot_resp.text
    assert 'action="/reset-password"' in forgot_resp.text
    assert '<input type="hidden" name="email" value="empleado@daymstock.com"' in forgot_resp.text
    assert 'name="token"' in forgot_resp.text
    assert '<input\n              type="email"' not in forgot_resp.text
    assert 'type="email"' not in forgot_resp.text

    # Extraer el link /reset-password?email=...&token=...
    marker = "/reset-password?email="
    start_idx = forgot_resp.text.index(marker)
    end_idx = forgot_resp.text.index('"', start_idx)
    reset_link = forgot_resp.text[start_idx:end_idx]
    token_part = reset_link.split("token=")[1]

    # 3. Validar token en /reset-password -> redirige a /change-password
    reset_resp = client.post(
        "/reset-password",
        data={"email": "empleado@daymstock.com", "token": token_part},
        follow_redirects=False,
    )
    assert reset_resp.status_code == 302
    assert reset_resp.headers["location"] == "/change-password"

    # 4. Mientras no cambie la contraseña, / redirige a /change-password
    dash_blocked = client.get("/", follow_redirects=False)
    assert dash_blocked.status_code == 302
    assert dash_blocked.headers["location"] == "/change-password"
    assert client.get("/change-password").status_code == 200

    # 5. Cambiar contraseña en /change-password -> desbloquea /
    change_resp = client.post(
        "/change-password",
        data={
            "new_password": "clave-web-nueva",
            "confirm_password": "clave-web-nueva",
        },
        follow_redirects=False,
    )
    assert change_resp.status_code == 302
    assert change_resp.headers["location"] == "/"
    dash_ok = client.get("/")
    assert dash_ok.status_code == 200
    assert 'href="/change-password"' not in dash_ok.text


def test_web_admin_reset_token_modal_and_send_email(
    client: TestClient, db_session: Session
) -> None:
    client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    target = find_user_by_email_or_username(db_session, "empleado@daymstock.com")
    assert target is not None

    modal_resp = client.post(f"/admin/users/{target.id}/reset-token")
    assert modal_resp.status_code == 200
    assert "Clave Temporal Generada" in modal_resp.text
    assert "Enviar por correo al usuario" in modal_resp.text

    token_marker = 'name="token" value="'
    t_start = modal_resp.text.index(token_marker) + len(token_marker)
    t_end = modal_resp.text.index('"', t_start)
    token_val = modal_resp.text[t_start:t_end]

    url_marker = 'name="reset_url" value="'
    u_start = modal_resp.text.index(url_marker) + len(url_marker)
    u_end = modal_resp.text.index('"', u_start)
    url_val = modal_resp.text[u_start:u_end]

    email_resp = client.post(
        f"/admin/users/{target.id}/send-reset-email",
        data={"token": token_val, "reset_url": url_val},
    )
    assert email_resp.status_code == 200
    assert "SMTP no configurado" in email_resp.text


def test_change_password_blocked_outside_recovery_and_admin_creates_without_password(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    # 1. Usuario autenticado normalmente no puede cambiar clave por API sin recuperación
    api_blocked = client.post(
        "/api/v1/auth/change-password",
        headers=admin_headers,
        json={"new_password": "otra-clave-segura"},
    )
    assert api_blocked.status_code == 403

    # 2. En web, /change-password redirige a / si must_change_password=False
    client.post(
        "/login",
        data={"email": "admin@daymstock.com", "password": "123456"},
        follow_redirects=False,
    )
    web_redirect = client.get("/change-password", follow_redirects=False)
    assert web_redirect.status_code == 302
    assert web_redirect.headers["location"] == "/"

    # 3. Admin crea usuario sin contraseña directa -> must_change_password=True
    created = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"name": "Nuevo Usuario", "email": "nuevo@daymstock.com", "role": "Empleado"},
    )
    assert created.status_code == 201
    assert created.json()["must_change_password"] is True


def test_ensure_schema_columns_upgrades_legacy_sqlite(tmp_path: Path) -> None:
    legacy_db = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{legacy_db}", future=True)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE usuarios (
                    id INTEGER PRIMARY KEY,
                    persona_id INTEGER NOT NULL,
                    rol_id INTEGER NOT NULL,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    bloqueado BOOLEAN NOT NULL DEFAULT 0,
                    activo BOOLEAN NOT NULL DEFAULT 1
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE productos (
                    id INTEGER PRIMARY KEY,
                    sku TEXT NOT NULL UNIQUE,
                    nombre TEXT NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE kardex (
                    id INTEGER PRIMARY KEY,
                    producto_id INTEGER NOT NULL,
                    cantidad NUMERIC NOT NULL
                )
                """
            )
        )

    ensure_schema_columns(engine)
    cols_u = {c["name"] for c in inspect(engine).get_columns("usuarios")}
    cols_p = {c["name"] for c in inspect(engine).get_columns("productos")}
    cols_k = {c["name"] for c in inspect(engine).get_columns("kardex")}
    assert "must_change_password" in cols_u
    assert "auth_user_id" in cols_u
    assert {"alto", "ancho", "area"}.issubset(cols_p)
    assert {"alto", "ancho", "area"}.issubset(cols_k)
    engine.dispose()


def test_reset_password_prefilled_hides_email_and_email_has_copy_option(
    client: TestClient,
) -> None:
    resp = client.get(
        "/reset-password?email=empleado@daymstock.com&token=ABCD-1234-EFGH&copy=1"
    )
    assert resp.status_code == 200
    assert '<input type="hidden" name="email" value="empleado@daymstock.com"' in resp.text
    assert 'type="email"' not in resp.text
    assert "Copiar llave" in resp.text

    email_html = build_reset_email_html(
        app_name="DaymStock Inventario",
        user_name="Empleado Bodega",
        token="ABCD-1234-EFGH",
        reset_url="http://127.0.0.1:8000/reset-password?email=empleado%40daymstock.com&token=ABCD-1234-EFGH",
        expires_minutes=30,
    )
    assert "Recuperación de contraseña" in email_html
    assert "Recibimos una solicitud" in email_html
    assert "Ingresar y cambiar contraseña" in email_html
    assert "<code" in email_html
    assert "user-select: all" in email_html
    assert "&amp;copy=1" not in email_html
    assert "Haz clic en la clave" not in email_html
