from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user_api_allow_password_change,
)
from app.models.inventory import AppUser
from app.schemas.auth import (
    AuthUserOut,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    ResetTokenLoginRequest,
    TokenResponse,
)
from app.services.email_service import send_reset_token_email
from app.services.inventory_service import ValidationBusinessError
from app.services.password_reset_service import (
    build_reset_url,
    change_user_password,
    consume_reset_token,
    create_reset_token_for_user,
)
from app.services.user_service import authenticate_user

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Autentica al usuario y emite un token JWT."""
    user = authenticate_user(db, payload.email, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas. Intente nuevamente.",
        )

    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return TokenResponse(
        access_token=token,
        user=AuthUserOut.model_validate(user),
    )


@router.get("/me", response_model=AuthUserOut)
def me(
    current_user: AppUser = Depends(get_current_user_api_allow_password_change),
) -> AuthUserOut:
    """Retorna el perfil del usuario autenticado."""
    return AuthUserOut.model_validate(current_user)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> ForgotPasswordResponse:
    """Genera un token temporal y lo envía al correo del usuario si la cuenta existe."""
    settings = get_settings()
    normalized_email = payload.email.strip().lower()
    user = db.scalar(
        select(AppUser).where(func.lower(AppUser.email) == normalized_email)
    )

    email_sent = False
    dev_token: str | None = None
    dev_reset_url: str | None = None

    if user is not None:
        raw_token, _record = create_reset_token_for_user(db, user)
        base_url = str(request.base_url).rstrip("/")
        reset_url = build_reset_url(user.email, raw_token, base_url=base_url)
        email_sent, _email_msg = send_reset_token_email(
            to_email=user.email,
            user_name=user.name,
            token=raw_token,
            reset_url=reset_url,
            expires_minutes=settings.reset_token_expire_minutes,
            generated_by_admin=False,
        )
        if settings.app_env == "development" and not settings.smtp_configured:
            dev_token = raw_token
            dev_reset_url = reset_url

    return ForgotPasswordResponse(
        message=(
            "Si el correo está registrado, enviamos un token temporal con instrucciones "
            "para restablecer tu contraseña."
        ),
        email_sent=email_sent,
        dev_token=dev_token,
        dev_reset_url=dev_reset_url,
    )


@router.post("/reset-login", response_model=TokenResponse)
def reset_login(
    payload: ResetTokenLoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Valida el token temporal, marca cambio obligatorio de contraseña y emite JWT."""
    user = consume_reset_token(db, payload.email, payload.token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El token temporal es inválido o ha expirado.",
        )

    token = create_access_token(user_id=user.id, email=user.email, role=user.role)
    return TokenResponse(
        access_token=token,
        user=AuthUserOut.model_validate(user),
    )


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: AppUser = Depends(get_current_user_api_allow_password_change),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Cambia la contraseña únicamente cuando el usuario ingresó mediante clave temporal."""
    if not current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El cambio de contraseña solo está disponible mediante recuperación con clave temporal.",
        )

    try:
        change_user_password(
            db,
            current_user,
            new_password=payload.new_password,
            current_password=payload.current_password,
        )
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return MessageResponse(message="Contraseña actualizada correctamente.")
