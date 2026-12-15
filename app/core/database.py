from collections.abc import Generator

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Clase base para los modelos ORM de SQLAlchemy."""


def create_engine_from_url(url: str) -> Engine:
    """Crea un Engine de SQLAlchemy configurado exclusivamente para PostgreSQL / Supabase."""
    if not url.startswith(("postgresql+psycopg://", "postgresql://", "postgres://")):
        raise ValueError(
            "Solo se admite conexión a PostgreSQL / Supabase. Revisa DATABASE_URL en .env."
        )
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
    table_names = set(inspector.get_table_names())

    with target_engine.begin() as conn:
        if "usuarios" in table_names:
            user_cols = {col["name"] for col in inspector.get_columns("usuarios")}
            if "must_change_password" not in user_cols:
                conn.execute(
                    text(
                        "ALTER TABLE usuarios ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT FALSE"
                    )
                )
            if "auth_user_id" not in user_cols:
                col_type = (
                    "UUID"
                    if target_engine.dialect.name == "postgresql"
                    else "VARCHAR(36)"
                )
                conn.execute(
                    text(f"ALTER TABLE usuarios ADD COLUMN auth_user_id {col_type}")
                )
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS ix_usuarios_auth_user_id ON usuarios (auth_user_id)"
                    )
                )

        measure_ddl = [
            ("alto", "NUMERIC(10, 3)"),
            ("ancho", "NUMERIC(10, 3)"),
            ("area", "NUMERIC(12, 4)"),
        ]
        for table_name in ("productos", "kardex"):
            if table_name not in table_names:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_type in measure_ddl:
                if col_name not in existing_cols:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                    )

        if "detalle_ordenes_venta" in table_names:
            dov_cols = {col["name"]: col for col in inspector.get_columns("detalle_ordenes_venta")}
            if "tipo_item" not in dov_cols:
                conn.execute(
                    text(
                        "ALTER TABLE detalle_ordenes_venta ADD COLUMN tipo_item VARCHAR(20) NOT NULL DEFAULT 'PRODUCTO'"
                    )
                )
            if "descripcion" not in dov_cols:
                conn.execute(
                    text("ALTER TABLE detalle_ordenes_venta ADD COLUMN descripcion VARCHAR(255)")
                )
            if "kardex_id" not in dov_cols:
                conn.execute(
                    text("ALTER TABLE detalle_ordenes_venta ADD COLUMN kardex_id BIGINT")
                )
            if (
                target_engine.dialect.name == "postgresql"
                and "producto_id" in dov_cols
                and not dov_cols["producto_id"].get("nullable", True)
            ):
                conn.execute(
                    text("ALTER TABLE detalle_ordenes_venta ALTER COLUMN producto_id DROP NOT NULL")
                )
            if target_engine.dialect.name == "postgresql":
                for uq in inspector.get_unique_constraints("detalle_ordenes_venta"):
                    if set(uq.get("column_names") or []) == {"orden_venta_id", "producto_id"}:
                        uq_name = uq.get("name")
                        if uq_name:
                            conn.execute(
                                text(
                                    f'ALTER TABLE detalle_ordenes_venta DROP CONSTRAINT IF EXISTS "{uq_name}"'
                                )
                            )

        if "detalle_facturas" in table_names:
            df_cols = {col["name"]: col for col in inspector.get_columns("detalle_facturas")}
            if "tipo_item" not in df_cols:
                conn.execute(
                    text(
                        "ALTER TABLE detalle_facturas ADD COLUMN tipo_item VARCHAR(20) NOT NULL DEFAULT 'PRODUCTO'"
                    )
                )
            if (
                target_engine.dialect.name == "postgresql"
                and "producto_id" in df_cols
                and not df_cols["producto_id"].get("nullable", True)
            ):
                conn.execute(
                    text("ALTER TABLE detalle_facturas ALTER COLUMN producto_id DROP NOT NULL")
                )


def get_db() -> Generator[Session, None, None]:
    """Dependencia FastAPI que provee una sesión de base de datos por petición."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
