from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.main import create_app
from app.models.inventory import Persona, Role, Usuario
from app.services.seed_service import seed_initial_data


@pytest.fixture(autouse=True)
def isolate_test_settings(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Aisla la configuración en pruebas para no leer credenciales reales de .env."""
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provee una base SQLite aislada y limpia con catálogos y 3 usuarios semilla."""
    db_path = tmp_path / "test_inventario.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_fk(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=engine, class_=Session
    )

    session = TestingSessionLocal()
    try:
        seed_initial_data(session)
        emp_role = session.scalar(select(Role).where(Role.nombre == "Empleado"))
        lec_role = session.scalar(select(Role).where(Role.nombre == "Lector"))
        assert emp_role is not None and lec_role is not None

        emp_persona = Persona(
            tipo_persona="NATURAL",
            tipo_documento="INTERNO",
            numero_documento="EMP-0001",
            nombres="Empleado",
            apellidos="Bodega",
            email="empleado@daymstock.com",
        )
        lec_persona = Persona(
            tipo_persona="NATURAL",
            tipo_documento="INTERNO",
            numero_documento="LEC-0001",
            nombres="Usuario",
            apellidos="Lector",
            email="lector@daymstock.com",
        )
        session.add_all([emp_persona, lec_persona])
        session.flush()

        session.add_all(
            [
                Usuario(
                    persona_id=emp_persona.id,
                    rol_id=emp_role.id,
                    username="empleado",
                    password_hash=hash_password("123456"),
                    must_change_password=False,
                ),
                Usuario(
                    persona_id=lec_persona.id,
                    rol_id=lec_role.id,
                    username="lector",
                    password_hash=hash_password("123456"),
                    must_change_password=False,
                ),
            ]
        )
        session.commit()
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Cliente HTTP de pruebas conectado a la base temporal aislada (sin tocar Supabase)."""
    app = create_app(init_db=False)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _login_headers(client: TestClient, email: str, password: str = "123456") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(client: TestClient) -> dict[str, str]:
    return _login_headers(client, "admin@daymstock.com")


@pytest.fixture()
def employee_headers(client: TestClient) -> dict[str, str]:
    return _login_headers(client, "empleado@daymstock.com")


@pytest.fixture()
def reader_headers(client: TestClient) -> dict[str, str]:
    return _login_headers(client, "lector@daymstock.com")
