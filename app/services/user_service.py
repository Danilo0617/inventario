import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.models.inventory import Kardex, Persona, Role, Usuario
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services.inventory_service import EntityNotFoundError, ValidationBusinessError
from app.services.supabase_auth_service import (
    SupabaseAuthError,
    admin_create_user,
    admin_delete_user,
    admin_find_user_by_email,
    admin_update_user,
    sign_in_with_password,
)
from app.utils import ensure_utc


class DuplicateEmailError(Exception):
    """Error lanzado al intentar registrar un correo electrónico duplicado."""


def _now_naive() -> datetime:
    """Retorna timestamp UTC sin tzinfo compatible con columnas TIMESTAMP."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _split_full_name(full_name: str) -> tuple[str, str | None]:
    """Divide un nombre completo en (nombres, apellidos)."""
    parts = full_name.strip().split(maxsplit=1)
    if not parts:
        return ("Usuario", None)
    if len(parts) == 1:
        return (parts[0], None)
    return (parts[0], parts[1])


def _generate_unique_username(db: Session, email: str) -> str:
    """Genera un username único derivado de la parte local del correo."""
    local = email.split("@", 1)[0].lower()
    base = re.sub(r"[^a-z0-9._-]", "", local)[:40] or "usuario"
    candidate = base
    counter = 1
    while db.scalar(select(Usuario).where(func.lower(Usuario.username) == candidate)) is not None:
        suffix = f"-{counter}"
        candidate = f"{base[: 50 - len(suffix)]}{suffix}"
        counter += 1
    return candidate


def _to_user_out(user: Usuario) -> UserOut:
    """Convierte un Usuario (con Persona y Role) a su representación pública."""
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        must_change_password=bool(user.must_change_password),
        created_at=ensure_utc(user.creado_en),
    )


def find_user_by_email_or_username(db: Session, identifier: str) -> Usuario | None:
    """Busca un usuario activo por correo electrónico (personas.email) o username."""
    norm = identifier.strip().lower()
    if not norm:
        return None
    return db.scalar(
        select(Usuario)
        .join(Usuario.persona)
        .where(
            or_(
                func.lower(Persona.email) == norm,
                func.lower(Usuario.username) == norm,
            )
        )
    )


def _provision_local_user_from_supabase(
    db: Session,
    auth_user: dict[str, Any],
) -> Usuario:
    """Crea o enlaza un Usuario local en public.usuarios a partir de auth.users."""
    uid = str(auth_user["id"])
    email = str(auth_user.get("email") or "").strip().lower()
    meta = auth_user.get("user_metadata") or {}
    full_name = str(meta.get("name") or (email.split("@", 1)[0] if email else "Usuario"))
    requested_role = str(meta.get("role") or "Empleado")

    existing_by_uid = db.scalar(select(Usuario).where(Usuario.auth_user_id == uid))
    if existing_by_uid is not None:
        return existing_by_uid

    persona = (
        db.scalar(select(Persona).where(func.lower(Persona.email) == email))
        if email
        else None
    )
    if persona is not None and persona.usuario is not None:
        persona.usuario.auth_user_id = uid
        persona.usuario.password_hash = "SUPABASE_AUTH"
        db.add(persona.usuario)
        db.flush()
        return persona.usuario

    if persona is None:
        nombres, apellidos = _split_full_name(full_name)
        persona = Persona(
            tipo_persona="NATURAL",
            tipo_documento="INTERNO",
            numero_documento=f"USR-{uuid.uuid4().hex[:10].upper()}",
            nombres=nombres,
            apellidos=apellidos,
            email=email or None,
        )
        db.add(persona)
        db.flush()

    role_obj = db.scalar(select(Role).where(Role.nombre == requested_role))
    if role_obj is None:
        role_obj = db.scalar(select(Role).where(Role.nombre == "Empleado"))
    if role_obj is None:
        role_obj = db.scalar(select(Role).order_by(Role.id.asc()))
    assert role_obj is not None

    user = Usuario(
        auth_user_id=uid,
        persona_id=persona.id,
        rol_id=role_obj.id,
        username=_generate_unique_username(db, email or "usuario"),
        password_hash="SUPABASE_AUTH",
        must_change_password=False,
        bloqueado=False,
        activo=True,
    )
    db.add(user)
    db.flush()
    return user


def authenticate_user(db: Session, email: str, password: str) -> Usuario | None:
    """Autentica al usuario con Supabase Auth (si está activo) o Argon2 local."""
    settings = get_settings()
    user = find_user_by_email_or_username(db, email)
    if user is not None and (not user.activo or user.bloqueado):
        return None

    if settings.supabase_auth_enabled:
        auth_email = user.email if user is not None else email.strip().lower()
        auth_data = sign_in_with_password(auth_email, password)
        if auth_data is not None:
            auth_user = auth_data.get("user") or {}
            uid = str(auth_user.get("id") or "")
            if user is None:
                user = _provision_local_user_from_supabase(db, auth_user)
                if not user.activo or user.bloqueado:
                    return None
            elif uid and user.auth_user_id != uid:
                user.auth_user_id = uid
                user.password_hash = "SUPABASE_AUTH"

            user.ultimo_acceso = _now_naive()
            db.add(user)
            db.commit()
            db.refresh(user)
            return user

        # Migración automática en primer inicio de sesión para usuarios locales previos
        if user is not None and user.auth_user_id is None:
            is_valid, _ = verify_password(password, user.password_hash)
            if is_valid:
                existing_supa = admin_find_user_by_email(user.email)
                if existing_supa is None:
                    supa_user = admin_create_user(
                        email=user.email,
                        password=password,
                        name=user.name,
                        role=user.role,
                    )
                else:
                    supa_user = admin_update_user(
                        str(existing_supa["id"]),
                        password=password,
                        name=user.name,
                        role=user.role,
                    )
                user.auth_user_id = str(supa_user["id"])
                user.password_hash = "SUPABASE_AUTH"
                user.ultimo_acceso = _now_naive()
                db.add(user)
                db.commit()
                db.refresh(user)
                return user

        return None

    if user is None:
        return None

    is_valid, needs_rehash = verify_password(password, user.password_hash)
    if not is_valid:
        return None

    if needs_rehash:
        user.password_hash = hash_password(password)
    user.ultimo_acceso = _now_naive()
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def list_users(db: Session) -> list[UserOut]:
    """Lista todos los usuarios ordenados por fecha de creación descendente."""
    users = db.scalars(select(Usuario).order_by(Usuario.creado_en.desc())).all()
    return [_to_user_out(u) for u in users]


def create_user(db: Session, data: UserCreate) -> UserOut:
    """Crea Persona, Usuario local y cuenta en Supabase Auth (si está activo)."""
    normalized_email = data.email.strip().lower()
    existing_persona = db.scalar(
        select(Persona).where(func.lower(Persona.email) == normalized_email)
    )
    if existing_persona is not None:
        raise DuplicateEmailError("Ya existe un usuario con ese correo electrónico.")

    role_obj = db.scalar(select(Role).where(Role.nombre == data.role))
    if role_obj is None:
        raise ValidationBusinessError(f"El rol '{data.role}' no existe en la tabla roles.")

    settings = get_settings()
    auth_user_id: str | None = None
    temp_secret = secrets.token_urlsafe(32)
    pwd_hash = hash_password(temp_secret)

    if settings.supabase_auth_enabled:
        if admin_find_user_by_email(normalized_email) is not None:
            raise DuplicateEmailError(
                "Ya existe un usuario con ese correo electrónico en Supabase Auth."
            )
        try:
            supa_user = admin_create_user(
                email=normalized_email,
                password=temp_secret,
                name=data.name,
                role=data.role,
            )
        except SupabaseAuthError as exc:
            raise ValidationBusinessError(str(exc)) from exc
        auth_user_id = str(supa_user["id"])
        pwd_hash = "SUPABASE_AUTH"

    nombres, apellidos = _split_full_name(data.name)
    persona = Persona(
        tipo_persona="NATURAL",
        tipo_documento="INTERNO",
        numero_documento=f"USR-{uuid.uuid4().hex[:10].upper()}",
        nombres=nombres,
        apellidos=apellidos,
        email=normalized_email,
    )
    db.add(persona)
    db.flush()

    user = Usuario(
        auth_user_id=auth_user_id,
        persona_id=persona.id,
        rol_id=role_obj.id,
        username=_generate_unique_username(db, normalized_email),
        password_hash=pwd_hash,
        must_change_password=True,
        bloqueado=False,
        activo=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_user_out(user)


def update_user(db: Session, user_id: int, data: UserUpdate) -> UserOut:
    """Actualiza nombre, correo o rol en public.usuarios y en auth.users si está enlazado."""
    user = db.get(Usuario, user_id)
    if user is None:
        raise EntityNotFoundError("Usuario no encontrado.")

    if data.email is not None:
        normalized_email = data.email.strip().lower()
        existing_persona = db.scalar(
            select(Persona).where(
                func.lower(Persona.email) == normalized_email,
                Persona.id != user.persona_id,
            )
        )
        if existing_persona is not None:
            raise DuplicateEmailError("Ya existe otro usuario con ese correo electrónico.")
        user.persona.email = normalized_email

    if data.name is not None:
        nombres, apellidos = _split_full_name(data.name)
        user.persona.nombres = nombres
        user.persona.apellidos = apellidos

    if data.role is not None:
        if user.role == "Admon" and data.role != "Admon":
            admin_count = (
                db.scalar(
                    select(func.count(Usuario.id))
                    .join(Usuario.rol)
                    .where(Role.nombre == "Admon")
                )
                or 0
            )
            if admin_count <= 1:
                raise ValidationBusinessError(
                    "No se puede quitar el rol de Administrador al último administrador del sistema."
                )
        role_obj = db.scalar(select(Role).where(Role.nombre == data.role))
        if role_obj is None:
            raise ValidationBusinessError(f"El rol '{data.role}' no existe en la tabla roles.")
        user.rol_id = role_obj.id

    settings = get_settings()
    if settings.supabase_auth_enabled and user.auth_user_id:
        try:
            admin_update_user(
                user.auth_user_id,
                email=data.email,
                name=data.name,
                role=data.role,
            )
        except SupabaseAuthError as exc:
            raise ValidationBusinessError(str(exc)) from exc

    db.add(user.persona)
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_user_out(user)


def delete_user(db: Session, user_id: int, current_user_id: int) -> None:
    """Elimina un usuario local y su cuenta en Supabase Auth si aplica."""
    if user_id == current_user_id:
        raise ValidationBusinessError("No puede eliminar su propio usuario en sesión.")

    user = db.get(Usuario, user_id)
    if user is None:
        raise EntityNotFoundError("Usuario no encontrado.")

    if user.role == "Admon":
        admin_count = (
            db.scalar(
                select(func.count(Usuario.id))
                .join(Usuario.rol)
                .where(Role.nombre == "Admon")
            )
            or 0
        )
        if admin_count <= 1:
            raise ValidationBusinessError(
                "No se puede eliminar al último Administrador del sistema."
            )

    kardex_refs = (
        db.scalar(select(func.count(Kardex.id)).where(Kardex.usuario_id == user_id)) or 0
    )
    if kardex_refs > 0:
        raise ValidationBusinessError(
            "No se puede eliminar el usuario porque tiene movimientos registrados en el Kardex."
        )

    auth_uid = user.auth_user_id
    persona = user.persona
    db.delete(user)
    db.flush()
    if persona is not None:
        db.delete(persona)
    db.commit()

    settings = get_settings()
    if settings.supabase_auth_enabled and auth_uid:
        admin_delete_user(auth_uid)
