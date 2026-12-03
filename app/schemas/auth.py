from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    """Credenciales para iniciar sesión vía API."""

    email: EmailStr
    password: str


class AuthUserOut(BaseModel):
    """Datos públicos del usuario autenticado."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    role: str
    must_change_password: bool = False


class TokenResponse(BaseModel):
    """Respuesta con token JWT y perfil del usuario."""

    access_token: str
    token_type: str = "bearer"
    user: AuthUserOut


class ForgotPasswordRequest(BaseModel):
    """Solicitud de recuperación de contraseña por correo."""

    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    """Respuesta al solicitar un token temporal de recuperación."""

    message: str
    email_sent: bool
    dev_token: str | None = None
    dev_reset_url: str | None = None


class ResetTokenLoginRequest(BaseModel):
    """Ingreso con correo y token temporal."""

    email: EmailStr
    token: str = Field(..., min_length=4, max_length=64)


class ChangePasswordRequest(BaseModel):
    """Cambio de contraseña dentro de la plataforma."""

    new_password: str = Field(..., min_length=6, max_length=255)
    current_password: str | None = None


class MessageResponse(BaseModel):
    """Respuesta simple con mensaje informativo."""

    message: str
