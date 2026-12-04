from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import api_router
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine, ensure_schema_columns, get_db
from app.core.security import WebAuthRedirect, WebPasswordChangeRequired
from app.services.user_service import seed_default_admin
from app.web.routes import router as web_router

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Inicializa tablas, columnas compatibles y usuario administrador por defecto al arrancar."""
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns(engine)
    with SessionLocal() as db:
        seed_default_admin(db)
    yield


def create_app(init_db: bool = True) -> FastAPI:
    """Construye y configura la instancia principal de FastAPI."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        description=(
            "API REST y aplicación web para la gestión de inventario DaymStock "
            "(FastAPI + SQLAlchemy + Jinja2 + HTMX)."
        ),
        lifespan=lifespan if init_db else None,
    )

    @app.exception_handler(WebAuthRedirect)
    async def web_auth_redirect_handler(
        _request: Request, _exc: WebAuthRedirect
    ) -> RedirectResponse:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)

    @app.exception_handler(WebPasswordChangeRequired)
    async def web_password_change_handler(
        _request: Request, _exc: WebPasswordChangeRequired
    ) -> RedirectResponse:
        return RedirectResponse(url="/change-password", status_code=status.HTTP_302_FOUND)

    @app.get("/health", tags=["Sistema"])
    def health_check(db: Session = Depends(get_db)) -> JSONResponse:
        """Verifica que el servidor y la conexión real a Supabase/PostgreSQL estén activos."""
        db.execute(text("SELECT 1"))
        return JSONResponse(
            content={
                "status": "ok",
                "database": settings.database_backend,
            }
        )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(api_router)
    app.include_router(web_router)
    return app


app = create_app()
