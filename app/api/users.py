from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models.inventory import Usuario
from app.schemas.user import (
    AdminResetTokenRequest,
    AdminResetTokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.email_service import send_reset_token_email
from app.services.inventory_service import EntityNotFoundError, ValidationBusinessError
from app.services.password_reset_service import build_reset_url, create_reset_token_for_user
from app.services.user_service import (
    DuplicateEmailError,
    create_user,
    delete_user,
    list_users,
    update_user,
)
from app.utils import ensure_utc

router = APIRouter(prefix="/users", tags=["Usuarios"])


@router.get("", response_model=list[UserOut])
def get_users(
    _admin: Usuario = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Lista todos los usuarios del sistema (solo Admon)."""
    return list_users(db)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def post_user(
    payload: UserCreate,
    _admin: Usuario = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Crea un nuevo usuario (solo Admon)."""
    try:
        return create_user(db, payload)
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put("/{user_id}", response_model=UserOut)
def put_user(
    user_id: int,
    payload: UserUpdate,
    _admin: Usuario = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Actualiza un usuario existente (solo Admon)."""
    try:
        return update_user(db, user_id, payload)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(
    user_id: int,
    admin: Usuario = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> Response:
    """Elimina un usuario (solo Admon)."""
    try:
        delete_user(db, user_id, current_user_id=admin.id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{user_id}/reset-token", response_model=AdminResetTokenResponse)
def generate_user_reset_token(
    request: Request,
    user_id: int,
    payload: AdminResetTokenRequest = Body(default_factory=AdminResetTokenRequest),
    admin: Usuario = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> AdminResetTokenResponse:
    """Genera una clave temporal de recuperación para un usuario (solo Admon)."""
    target_user = db.get(Usuario, user_id)
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado.",
        )

    settings = get_settings()
    raw_token, record = create_reset_token_for_user(
        db,
        target_user,
        created_by_id=admin.id,
    )
    base_url = str(request.base_url).rstrip("/")
    reset_url = build_reset_url(target_user.email, raw_token, base_url=base_url)

    email_sent = False
    email_message = "Clave generada. Puedes copiarla o enviarla por correo al usuario."
    if payload.send_email:
        email_sent, email_message = send_reset_token_email(
            to_email=target_user.email,
            user_name=target_user.name,
            token=raw_token,
            reset_url=reset_url,
            expires_minutes=settings.reset_token_expire_minutes,
            generated_by_admin=True,
        )

    return AdminResetTokenResponse(
        user_id=target_user.id,
        user_name=target_user.name,
        email=target_user.email,
        token=raw_token,
        reset_url=reset_url,
        expires_at=ensure_utc(record.expires_at),
        expires_minutes=settings.reset_token_expire_minutes,
        email_sent=email_sent,
        email_message=email_message,
    )
