from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Configuración central de la aplicación cargada desde variables de entorno o .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DaymStock Inventario"
    app_env: str = "development"
    secret_key: str = "dev-secret-key-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    database_url: str = ""
    cookie_name: str = "daymstock_token"
    app_base_url: str = "http://127.0.0.1:8000"
    render_external_url: str = ""
    reset_token_expire_minutes: int = 30
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    @property
    def supabase_auth_enabled(self) -> bool:
        """Indica si Supabase Auth (auth.users) está configurado con URL y llaves."""
        return bool(
            self.supabase_url.strip()
            and self.supabase_anon_key.strip()
            and self.supabase_service_role_key.strip()
        )

    @property
    def is_production(self) -> bool:
        """Indica si la aplicación corre en modo producción."""
        return self.app_env.strip().lower() == "production"

    @property
    def public_base_url(self) -> str:
        """Retorna la URL pública base priorizando APP_BASE_URL y luego RENDER_EXTERNAL_URL."""
        custom = self.app_base_url.strip().rstrip("/")
        if custom and custom != "http://127.0.0.1:8000":
            return custom
        render_url = self.render_external_url.strip().rstrip("/")
        if render_url:
            return render_url
        return custom or "http://127.0.0.1:8000"

    @property
    def smtp_configured(self) -> bool:
        """Indica si hay un servidor SMTP configurado para envío de correos."""
        return bool(self.smtp_host.strip())

    @property
    def normalized_database_url(self) -> str:
        """Valida y normaliza la URL de PostgreSQL / Supabase para el driver psycopg v3."""
        url = self.database_url.strip()
        if not url:
            raise ValueError(
                "DATABASE_URL no está configurada. Define la URI de PostgreSQL/Supabase en .env."
            )
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        if url.startswith("postgresql+psycopg://"):
            return url
        raise ValueError(
            "Solo se admite PostgreSQL / Supabase en DATABASE_URL "
            "(debe iniciar con postgres://, postgresql:// o postgresql+psycopg://)."
        )

    @property
    def database_backend(self) -> str:
        """Retorna el motor de base de datos activo ('postgresql')."""
        return "postgresql"


@lru_cache
def get_settings() -> Settings:
    """Retorna la instancia en caché de la configuración."""
    return Settings()
