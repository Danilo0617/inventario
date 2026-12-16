from typing import Any

import httpx

from app.core.config import get_settings

_HTTP_TIMEOUT = 10.0


class SupabaseAuthError(Exception):
    """Error lanzado cuando falla la comunicación o validación en Supabase Auth."""


def _extract_error_message(response: httpx.Response) -> str:
    """Extrae el mensaje de error legible devuelto por GoTrue / Supabase Auth."""
    try:
        data = response.json()
        if isinstance(data, dict):
            for key in ("msg", "message", "error_description", "detail", "error"):
                val = data.get(key)
                if val:
                    return str(val)
    except ValueError:
        pass
    return f"Error de Supabase Auth ({response.status_code})."


def _anon_headers() -> dict[str, str]:
    settings = get_settings()
    key = settings.supabase_anon_key.strip()
    return {"apikey": key, "Content-Type": "application/json"}


def _admin_headers() -> dict[str, str]:
    settings = get_settings()
    key = settings.supabase_service_role_key.strip()
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _auth_base_url() -> str:
    return get_settings().supabase_url.strip().rstrip("/") + "/auth/v1"


def sign_in_with_password(email: str, password: str) -> dict[str, Any] | None:
    """Autentica correo y contraseña contra Supabase Auth; retorna None si credenciales inválidas."""
    try:
        resp = httpx.post(
            f"{_auth_base_url()}/token?grant_type=password",
            headers=_anon_headers(),
            json={"email": email.strip().lower(), "password": password},
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(f"No se pudo conectar con Supabase Auth: {exc}") from exc

    if resp.status_code == 200:
        return resp.json()
    if resp.status_code in (400, 401):
        return None
    raise SupabaseAuthError(_extract_error_message(resp))


def get_user_from_access_token(access_token: str) -> dict[str, Any] | None:
    """Valida un Access Token emitido por Supabase Auth y retorna el usuario asociado."""
    settings = get_settings()
    try:
        resp = httpx.get(
            f"{_auth_base_url()}/user",
            headers={
                "apikey": settings.supabase_anon_key.strip(),
                "Authorization": f"Bearer {access_token}",
            },
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError:
        return None

    if resp.status_code == 200:
        return resp.json()
    return None


def admin_find_user_by_email(email: str) -> dict[str, Any] | None:
    """Busca un usuario existente en auth.users por correo usando la API de administración."""
    target = email.strip().lower()
    if not target:
        return None
    try:
        resp = httpx.get(
            f"{_auth_base_url()}/admin/users",
            headers=_admin_headers(),
            params={"page": 1, "per_page": 1000},
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(f"Error consultando auth.users: {exc}") from exc

    if resp.status_code != 200:
        raise SupabaseAuthError(_extract_error_message(resp))

    for user in resp.json().get("users", []):
        if str(user.get("email") or "").strip().lower() == target:
            return user
    return None


def admin_create_user(
    email: str,
    password: str,
    name: str,
    role: str,
    email_confirm: bool = True,
) -> dict[str, Any]:
    """Crea un usuario en auth.users vía Admin API con metadatos de perfil y rol."""
    try:
        resp = httpx.post(
            f"{_auth_base_url()}/admin/users",
            headers=_admin_headers(),
            json={
                "email": email.strip().lower(),
                "password": password,
                "email_confirm": email_confirm,
                "user_metadata": {"name": name.strip(), "role": role},
            },
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(f"Error creando usuario en Supabase Auth: {exc}") from exc

    if resp.status_code in (200, 201):
        data = resp.json()
        return data.get("user") or data
    raise SupabaseAuthError(_extract_error_message(resp))


def admin_update_user(
    auth_user_id: str,
    *,
    email: str | None = None,
    password: str | None = None,
    name: str | None = None,
    role: str | None = None,
) -> dict[str, Any]:
    """Actualiza correo, contraseña o metadatos de un usuario en auth.users."""
    payload: dict[str, Any] = {}
    if email is not None:
        payload["email"] = email.strip().lower()
        payload["email_confirm"] = True
    if password is not None:
        payload["password"] = password
    metadata: dict[str, Any] = {}
    if name is not None:
        metadata["name"] = name.strip()
    if role is not None:
        metadata["role"] = role
    if metadata:
        payload["user_metadata"] = metadata

    if not payload:
        return {"id": auth_user_id}

    try:
        resp = httpx.put(
            f"{_auth_base_url()}/admin/users/{auth_user_id}",
            headers=_admin_headers(),
            json=payload,
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(f"Error actualizando usuario en Supabase Auth: {exc}") from exc

    if resp.status_code == 200:
        data = resp.json()
        return data.get("user") or data
    raise SupabaseAuthError(_extract_error_message(resp))


def admin_delete_user(auth_user_id: str) -> None:
    """Elimina un usuario en auth.users vía Admin API."""
    try:
        resp = httpx.delete(
            f"{_auth_base_url()}/admin/users/{auth_user_id}",
            headers=_admin_headers(),
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(f"Error eliminando usuario en Supabase Auth: {exc}") from exc

    if resp.status_code not in (200, 204, 404):
        raise SupabaseAuthError(_extract_error_message(resp))


def send_password_recovery_email(
    email: str,
    redirect_to: str | None = None,
) -> None:
    """Solicita a Supabase Auth enviar el correo oficial de recuperación de contraseña."""
    params = {"redirect_to": redirect_to} if redirect_to else None
    try:
        resp = httpx.post(
            f"{_auth_base_url()}/recover",
            headers=_anon_headers(),
            params=params,
            json={"email": email.strip().lower()},
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError(
            f"No se pudo conectar con Supabase Auth para recuperación: {exc}"
        ) from exc

    if resp.status_code not in (200, 204):
        raise SupabaseAuthError(_extract_error_message(resp))


def verify_recovery_token_hash(token_hash: str) -> dict[str, Any] | None:
    """Verifica un token_hash de recuperación emitido por Supabase Auth (/auth/v1/verify)."""
    cleaned = token_hash.strip()
    if not cleaned:
        return None
    try:
        resp = httpx.post(
            f"{_auth_base_url()}/verify",
            headers=_anon_headers(),
            json={"token_hash": cleaned, "type": "recovery"},
            timeout=_HTTP_TIMEOUT,
        )
    except httpx.HTTPError:
        return None

    if resp.status_code == 200:
        return resp.json()
    return None
