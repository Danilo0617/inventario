from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

UserRole = Literal["Admon", "Encargado", "Empleado", "Lector"]


class UserCreate(BaseModel):
    """Payload para crear un usuario (sin contraseña directa; usará clave temporal)."""

    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    role: UserRole = "Empleado"


class UserUpdate(BaseModel):
    """Payload para editar los datos y rol de un usuario."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = None
    role: UserRole | None = None


class UserOut(BaseModel):
    """Representación pública de un usuario (sin exponer contraseña)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: str
    must_change_password: bool = False
    created_at: datetime


class AdminResetTokenRequest(BaseModel):
    """Opciones para generación de clave temporal por el administrador."""

    send_email: bool = False


class AdminResetTokenResponse(BaseModel):
    """Respuesta al generar una clave temporal para un usuario."""

    user_id: int
    user_name: str
    email: str
    token: str
    reset_url: str
    expires_at: datetime
    expires_minutes: int
    email_sent: bool
    email_message: str
