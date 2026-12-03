import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.inventory import AppUser
from app.schemas.user import UserCreate, UserOut, UserUpdate
from app.services.inventory_service import EntityNotFoundError, ValidationBusinessError
from app.utils import ensure_utc


class DuplicateEmailError(Exception):
    """Error lanzado al intentar registrar un correo electrónico duplicado."""


def _to_user_out(user: AppUser) -> UserOut:
    """Convierte un AppUser a su representación pública sin contraseña."""
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        must_change_password=bool(user.must_change_password),
        created_at=ensure_utc(user.created_at),
    )


def seed_default_admin(db: Session) -> None:
    """Crea el usuario administrador inicial si no existe ningún usuario en la base."""
    user_count = db.scalar(select(func.count(AppUser.id))) or 0
    if user_count == 0:
        admin = AppUser(
            name="Administrador",
            email="admin@daymstock.com",
            password=hash_password("123456"),
            role="Admon",
        )
        db.add(admin)
        db.commit()


def authenticate_user(db: Session, email: str, password: str) -> AppUser | None:
    """Valida credenciales de usuario y actualiza contraseñas legacy a Argon2."""
    normalized_email = email.strip().lower()
    user = db.scalar(
        select(AppUser).where(func.lower(AppUser.email) == normalized_email)
    )
    if user is None:
        return None

    is_valid, needs_rehash = verify_password(password, user.password)
    if not is_valid:
        return None

    if needs_rehash:
        user.password = hash_password(password)
        db.add(user)
        db.commit()
        db.refresh(user)

    return user


def list_users(db: Session) -> list[UserOut]:
    """Lista todos los usuarios ordenados por fecha de creación descendente."""
    users = db.scalars(select(AppUser).order_by(AppUser.created_at.desc())).all()
    return [_to_user_out(u) for u in users]


def create_user(db: Session, data: UserCreate) -> UserOut:
    """Crea un usuario con contraseña aleatoria interna; definirá su clave al recuperar acceso."""
    normalized_email = data.email.strip().lower()
    existing = db.scalar(
        select(AppUser).where(func.lower(AppUser.email) == normalized_email)
    )
    if existing is not None:
        raise DuplicateEmailError("Ya existe un usuario con ese correo electrónico.")

    user = AppUser(
        name=data.name.strip(),
        email=normalized_email,
        password=hash_password(secrets.token_urlsafe(32)),
        role=data.role,
        must_change_password=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_user_out(user)


def update_user(db: Session, user_id: str, data: UserUpdate) -> UserOut:
    """Actualiza nombre, correo o rol de un usuario existente."""
    user = db.get(AppUser, user_id)
    if user is None:
        raise EntityNotFoundError("Usuario no encontrado.")

    if data.email is not None:
        normalized_email = data.email.strip().lower()
        existing = db.scalar(
            select(AppUser).where(
                func.lower(AppUser.email) == normalized_email,
                AppUser.id != user_id,
            )
        )
        if existing is not None:
            raise DuplicateEmailError("Ya existe otro usuario con ese correo electrónico.")
        user.email = normalized_email

    if data.name is not None:
        user.name = data.name.strip()
    if data.role is not None:
        if user.role == "Admon" and data.role != "Admon":
            admin_count = db.scalar(
                select(func.count(AppUser.id)).where(AppUser.role == "Admon")
            ) or 0
            if admin_count <= 1:
                raise ValidationBusinessError(
                    "No se puede quitar el rol de Administrador al último administrador del sistema."
                )
        user.role = data.role

    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_user_out(user)


def delete_user(db: Session, user_id: str, current_user_id: str) -> None:
    """Elimina un usuario evitando eliminar al usuario actual o al último Admon."""
    if user_id == current_user_id:
        raise ValidationBusinessError("No puede eliminar su propio usuario en sesión.")

    user = db.get(AppUser, user_id)
    if user is None:
        raise EntityNotFoundError("Usuario no encontrado.")

    if user.role == "Admon":
        admin_count = db.scalar(
            select(func.count(AppUser.id)).where(AppUser.role == "Admon")
        ) or 0
        if admin_count <= 1:
            raise ValidationBusinessError(
                "No se puede eliminar al último Administrador del sistema."
            )

    db.delete(user)
    db.commit()
