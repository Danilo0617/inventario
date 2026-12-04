from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.main import create_app
from app.models.inventory import AppUser


@pytest.fixture(autouse=True)
def isolate_test_settings(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Aisla la configuración en pruebas para no leer credenciales SMTP reales de .env."""
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provee una base SQLite aislada y limpia para cada prueba."""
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
        # Usuarios semilla para pruebas por rol
        session.add_all(
            [
                AppUser(
                    name="Admin Principal",
                    email="admin@daymstock.com",
                    password=hash_password("123456"),
                    role="Admon",
                ),
                AppUser(
                    name="Empleado Bodega",
                    email="empleado@daymstock.com",
                    password=hash_password("123456"),
                    role="Empleado",
                ),
                AppUser(
                    name="Usuario Lector",
                    email="lector@daymstock.com",
                    password=hash_password("123456"),
                    role="Lector",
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
