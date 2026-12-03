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
    database_url: str = "sqlite:///./inventario.db"
    cookie_name: str = "daymstock_token"
    app_base_url: str = "http://127.0.0.1:8000"
    reset_token_expire_minutes: int = 30
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False

    @property
    def smtp_configured(self) -> bool:
        """Indica si hay un servidor SMTP configurado para envío de correos."""
        return bool(self.smtp_host.strip())

    @property
    def normalized_database_url(self) -> str:
        """Normaliza esquemas postgres:// o postgresql:// para usar el driver psycopg v3."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def database_backend(self) -> str:
        """Retorna el tipo de motor de base de datos activo ('sqlite' o 'postgresql')."""
        url = self.normalized_database_url.lower()
        if url.startswith("sqlite"):
            return "sqlite"
        if url.startswith("postgresql"):
            return "postgresql"
        return url.split(":", 1)[0]


@lru_cache
def get_settings() -> Settings:
    """Retorna la instancia en caché de la configuración."""
    return Settings()
