import hmac
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.inventory import AppUser

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)


class WebAuthRedirect(Exception):
    """Excepción interna para redirigir peticiones web no autenticadas al login."""


class WebPasswordChangeRequired(Exception):
    """Excepción interna para forzar el cambio de contraseña dentro de la plataforma."""


def hash_password(plain: str) -> str:
    """Genera un hash Argon2 seguro a partir de una contraseña en texto plano."""
    return password_hasher.hash(plain)


def verify_password(plain: str, stored: str) -> tuple[bool, bool]:
    """Verifica una contraseña y retorna (es_valida, requiere_rehash).

    Soporta contraseñas legacy en texto plano provenientes de Supabase para
    migrarlas automáticamente a Argon2 en el primer inicio de sesión.
    """
    if not stored:
        return False, False

    if stored.startswith("$argon2") or stored.startswith("$2"):
        try:
            verified, updated_hash = password_hasher.verify_and_update(plain, stored)
            return verified, bool(verified and updated_hash is not None)
        except Exception:
            return False, False

    is_legacy_match = hmac.compare_digest(plain, stored)
    return is_legacy_match, is_legacy_match


def create_access_token(user_id: str, email: str, role: str) -> str:
    """Genera un JWT firmado con los datos esenciales del usuario."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decodifica y valida un token JWT; retorna None si es inválido o expiró."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        if not payload.get("sub"):
            return None
        return payload
    except jwt.PyJWTError:
        return None


def _extract_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    """Extrae el JWT del encabezado Authorization Bearer o de la cookie HttpOnly."""
    if credentials and credentials.credentials:
        return credentials.credentials
    settings = get_settings()
    return request.cookies.get(settings.cookie_name)


def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AppUser | None:
    """Retorna el usuario autenticado si existe un token válido, o None en caso contrario."""
    token = _extract_token(request, credentials)
    if not token:
        return None
    payload = decode_access_token(token)
    if not payload:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    return db.get(AppUser, user_id)


def get_current_user_api_allow_password_change(
    user: AppUser | None = Depends(get_optional_user),
) -> AppUser:
    """Dependencia para endpoints API de sesión/cambio de clave (permite must_change_password=True)."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No autenticado o sesión expirada.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user_api(
    user: AppUser = Depends(get_current_user_api_allow_password_change),
) -> AppUser:
    """Dependencia para endpoints API que exige autenticación y clave definitiva."""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Debe cambiar su contraseña antes de continuar.",
        )
    return user


def get_current_user_web_allow_password_change(
    user: AppUser | None = Depends(get_optional_user),
) -> AppUser:
    """Dependencia web que redirige al login si no hay sesión, permitiendo must_change_password."""
    if user is None:
        raise WebAuthRedirect()
    return user


def get_current_user_web(
    user: AppUser = Depends(get_current_user_web_allow_password_change),
) -> AppUser:
    """Dependencia web que exige sesión válida y cambio de contraseña completado."""
    if user.must_change_password:
        raise WebPasswordChangeRequired()
    return user


def require_roles(*roles: str) -> Callable[..., AppUser]:
    """Fábrica de dependencias para exigir que el usuario tenga uno de los roles dados."""

    def _role_checker(current_user: AppUser = Depends(get_current_user_api)) -> AppUser:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tiene permisos suficientes para realizar esta acción.",
            )
        return current_user

    return _role_checker
