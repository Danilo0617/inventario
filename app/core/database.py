from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Clase base para los modelos ORM de SQLAlchemy."""


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    """Habilita PRAGMA foreign_keys=ON en cada conexión SQLite."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_engine_from_url(url: str) -> Engine:
    """Crea un Engine de SQLAlchemy configurado para SQLite o PostgreSQL."""
    if url.startswith("sqlite"):
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            future=True,
        )
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
        return engine

    return create_engine(
        url,
        pool_pre_ping=True,
        future=True,
    )


settings = get_settings()
engine = create_engine_from_url(settings.normalized_database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def ensure_schema_columns(target_engine: Engine) -> None:
    """Agrega columnas nuevas de forma idempotente en bases existentes sin pérdida de datos."""
    inspector = inspect(target_engine)
    if "app_users" not in inspector.get_table_names():
        return
    columns = {col["name"] for col in inspector.get_columns("app_users")}
    if "must_change_password" not in columns:
        with target_engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE app_users ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT FALSE"
                )
            )


def get_db() -> Generator[Session, None, None]:
    """Dependencia FastAPI que provee una sesión de base de datos por petición."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
