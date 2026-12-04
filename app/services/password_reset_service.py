import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.models.inventory import AppUser, PasswordResetToken
from app.services.inventory_service import ValidationBusinessError
from app.utils import ensure_utc

_TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def normalize_token(raw: str) -> str:
    """Normaliza un token eliminando espacios y guiones y pasándolo a mayúsculas."""
    return "".join(ch for ch in raw.strip().upper() if ch.isalnum())


def hash_reset_token(raw: str) -> str:
    """Calcula el hash SHA-256 del token normalizado para almacenarlo de forma segura."""
    return hashlib.sha256(normalize_token(raw).encode("utf-8")).hexdigest()


def generate_readable_token() -> str:
    """Genera un token temporal legible de 12 caracteres agrupado en XXXX-XXXX-XXXX."""
    chars = [secrets.choice(_TOKEN_ALPHABET) for _ in range(12)]
    return f"{''.join(chars[0:4])}-{''.join(chars[4:8])}-{''.join(chars[8:12])}"


def build_reset_url(email: str, token: str, base_url: str | None = None) -> str:
    """Construye la URL directa para ingresar con el token temporal."""
    settings = get_settings()
    base = (base_url or settings.public_base_url).rstrip("/")
    return f"{base}/reset-password?email={quote(email)}&token={quote(token)}"


def invalidate_active_tokens(db: Session, user_id: str) -> None:
    """Marca como usados los tokens temporales aún activos de un usuario."""
    now = datetime.now(timezone.utc)
    active_tokens = db.scalars(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used_at.is_(None),
        )
    ).all()
    for item in active_tokens:
        item.used_at = now
        db.add(item)


def create_reset_token_for_user(
    db: Session,
    user: AppUser,
    created_by_id: str | None = None,
    expires_minutes: int | None = None,
) -> tuple[str, PasswordResetToken]:
    """Genera y persiste un nuevo token temporal de recuperación para un usuario."""
    settings = get_settings()
    ttl = expires_minutes if expires_minutes is not None else settings.reset_token_expire_minutes
    now = datetime.now(timezone.utc)

    invalidate_active_tokens(db, user.id)

    raw_token = generate_readable_token()
    record = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_reset_token(raw_token),
        expires_at=now + timedelta(minutes=ttl),
        created_by_id=created_by_id,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return raw_token, record


def verify_active_token_for_user(
    db: Session,
    user_id: str,
    raw_token: str,
) -> PasswordResetToken | None:
    """Verifica si existe un token activo (sin usar ni expirar) para el usuario dado."""
    normalized = normalize_token(raw_token)
    if not normalized:
        return None
    token_hash = hash_reset_token(normalized)
    record = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
        )
    )
    if record is None:
        return None
    if ensure_utc(record.expires_at) <= datetime.now(timezone.utc):
        return None
    return record


def consume_reset_token(db: Session, email: str, raw_token: str) -> AppUser | None:
    """Valida y consume un token temporal, marcando must_change_password=True en el usuario."""
    normalized_email = email.strip().lower()
    user = db.scalar(
        select(AppUser).where(func.lower(AppUser.email) == normalized_email)
    )
    if user is None:
        return None

    record = verify_active_token_for_user(db, user.id, raw_token)
    if record is None:
        return None

    now = datetime.now(timezone.utc)
    record.used_at = now
    user.must_change_password = True
    db.add(record)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def change_user_password(
    db: Session,
    user: AppUser,
    new_password: str,
    current_password: str | None = None,
) -> AppUser:
    """Actualiza la contraseña del usuario y desbloquea la bandera must_change_password."""
    if len(new_password.strip()) < 6:
        raise ValidationBusinessError(
            "La nueva contraseña debe tener al menos 6 caracteres."
        )

    if not user.must_change_password:
        if not current_password:
            raise ValidationBusinessError("Debe ingresar su contraseña actual.")
        is_valid, _ = verify_password(current_password, user.password)
        if not is_valid:
            raise ValidationBusinessError("La contraseña actual es incorrecta.")

    user.password = hash_password(new_password)
    user.must_change_password = False
    invalidate_active_tokens(db, user.id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
