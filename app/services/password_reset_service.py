import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.models.inventory import PasswordResetToken, Usuario
from app.services.inventory_service import ValidationBusinessError
from app.services.supabase_auth_service import (
    SupabaseAuthError,
    admin_create_user,
    admin_find_user_by_email,
    admin_update_user,
    get_user_from_access_token,
    send_password_recovery_email,
    sign_in_with_password,
    verify_recovery_token_hash,
)
from app.services.user_service import find_user_by_email_or_username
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


def invalidate_active_tokens(db: Session, user_id: int) -> None:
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
    user: Usuario,
    created_by_id: int | None = None,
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
    user_id: int,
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


def consume_reset_token(db: Session, email: str, raw_token: str) -> Usuario | None:
    """Valida y consume un token temporal, marcando must_change_password=True en el usuario."""
    user = find_user_by_email_or_username(db, email)
    if user is None or not user.activo or user.bloqueado:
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
    user: Usuario,
    new_password: str,
    current_password: str | None = None,
) -> Usuario:
    """Actualiza la contraseña (en Supabase Auth o local) y desbloquea must_change_password."""
    if len(new_password.strip()) < 6:
        raise ValidationBusinessError(
            "La nueva contraseña debe tener al menos 6 caracteres."
        )

    settings = get_settings()

    if not user.must_change_password:
        if not current_password:
            raise ValidationBusinessError("Debe ingresar su contraseña actual.")
        if settings.supabase_auth_enabled and user.auth_user_id:
            if sign_in_with_password(user.email, current_password) is None:
                raise ValidationBusinessError("La contraseña actual es incorrecta.")
        else:
            is_valid, _ = verify_password(current_password, user.password_hash)
            if not is_valid:
                raise ValidationBusinessError("La contraseña actual es incorrecta.")

    if settings.supabase_auth_enabled:
        try:
            if user.auth_user_id:
                admin_update_user(user.auth_user_id, password=new_password)
            else:
                existing = admin_find_user_by_email(user.email)
                if existing is not None:
                    supa_user = admin_update_user(
                        str(existing["id"]),
                        password=new_password,
                        name=user.name,
                        role=user.role,
                    )
                else:
                    supa_user = admin_create_user(
                        email=user.email,
                        password=new_password,
                        name=user.name,
                        role=user.role,
                    )
                user.auth_user_id = str(supa_user["id"])
        except SupabaseAuthError as exc:
            raise ValidationBusinessError(str(exc)) from exc
        user.password_hash = "SUPABASE_AUTH"
    else:
        user.password_hash = hash_password(new_password)

    user.must_change_password = False
    invalidate_active_tokens(db, user.id)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def trigger_supabase_recovery_for_user(
    db: Session,
    user: Usuario,
    redirect_to: str,
) -> tuple[bool, str]:
    """Asegura el usuario en auth.users y envía el correo de recuperación vía Supabase Auth."""
    try:
        if not user.auth_user_id:
            existing = admin_find_user_by_email(user.email)
            if existing is not None:
                uid = str(existing["id"])
            else:
                created = admin_create_user(
                    email=user.email,
                    password=secrets.token_urlsafe(24),
                    name=user.name,
                    role=user.role,
                    email_confirm=True,
                )
                uid = str(created["id"])
            user.auth_user_id = uid
            db.add(user)
            db.commit()
            db.refresh(user)

        send_password_recovery_email(email=user.email, redirect_to=redirect_to)
        return True, "Enlace de recuperación enviado por correo vía Supabase Auth."
    except SupabaseAuthError as exc:
        return False, f"No se pudo enviar el correo vía Supabase Auth: {exc}"


def activate_supabase_recovery_session(
    db: Session,
    *,
    access_token: str | None = None,
    token_hash: str | None = None,
) -> Usuario | None:
    """Valida el enlace/token de recuperación de Supabase y habilita /change-password."""
    sb_user: dict | None = None
    if token_hash and token_hash.strip():
        verified = verify_recovery_token_hash(token_hash)
        if isinstance(verified, dict):
            sb_user = verified.get("user") if isinstance(verified.get("user"), dict) else verified
    elif access_token and access_token.strip():
        sb_user = get_user_from_access_token(access_token.strip())

    if not isinstance(sb_user, dict):
        return None

    sb_uid = str(sb_user.get("id") or "").strip()
    sb_email = str(sb_user.get("email") or "").strip().lower()

    user: Usuario | None = None
    if sb_uid:
        user = db.scalar(select(Usuario).where(Usuario.auth_user_id == sb_uid))
    if user is None and sb_email:
        user = find_user_by_email_or_username(db, sb_email)

    if user is None or not user.activo or user.bloqueado:
        return None

    if sb_uid and not user.auth_user_id:
        user.auth_user_id = sb_uid
    user.must_change_password = True
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
