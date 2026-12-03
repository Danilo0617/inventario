import html
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def build_reset_email_html(
    app_name: str,
    user_name: str,
    token: str,
    reset_url: str,
    expires_minutes: int,
    generated_by_admin: bool = False,
) -> str:
    """Construye el correo con el diseño original e ícono visual de copiar sin redirección."""
    origin_text = (
        "Un administrador de DaymStock ha generado una clave temporal para restablecer tu contraseña."
        if generated_by_admin
        else "Recibimos una solicitud para restablecer la contraseña de tu cuenta en DaymStock."
    )
    safe_name = html.escape(user_name)
    safe_token = html.escape(token)
    safe_url = html.escape(reset_url)

    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 560px; margin: 0 auto; border: 1px solid #e5e7eb; border-radius: 12px; overflow: hidden; background-color: #ffffff;">
      <div style="background-color: #001f3f; color: #ffffff; padding: 20px 24px;">
        <h2 style="margin: 0; font-size: 20px;">{html.escape(app_name)}</h2>
        <p style="margin: 4px 0 0; color: #bfdbfe; font-size: 13px;">Recuperación de contraseña</p>
      </div>
      <div style="padding: 24px; color: #1f2937; font-size: 14px; line-height: 1.5;">
        <p>Hola <strong>{safe_name}</strong>,</p>
        <p>{html.escape(origin_text)}</p>
        <div style="margin: 18px 0; padding: 14px; background-color: #f3f4f6; border-radius: 8px; text-align: center;">
          <div style="font-size: 11px; text-transform: uppercase; color: #6b7280; margin-bottom: 6px; user-select: none; -webkit-user-select: none;">CLAVE TEMPORAL</div>
          <code style="font-size: 22px; font-weight: bold; letter-spacing: 2px; font-family: monospace; color: #001f3f; user-select: all; -webkit-user-select: all; -moz-user-select: all; cursor: pointer;">{safe_token}</code>
        </div>
        <p style="text-align: center; margin: 20px 0;">
          <a href="{safe_url}" style="display: inline-block; background-color: #001f3f; color: #ffffff; text-decoration: none; padding: 10px 20px; border-radius: 8px; font-weight: bold;">
            Ingresar y cambiar contraseña
          </a>
        </p>
        <p style="font-size: 12px; color: #6b7280;">
          Esta clave expira en <strong>{expires_minutes} minutos</strong> y es de un solo uso.
          Al ingresar, la plataforma te pedirá definir una nueva contraseña permanente.
        </p>
      </div>
    </div>
    """


def send_reset_token_email(
    to_email: str,
    user_name: str,
    token: str,
    reset_url: str,
    expires_minutes: int,
    generated_by_admin: bool = False,
) -> tuple[bool, str]:
    """Envía la clave temporal de recuperación por SMTP o la registra si no hay SMTP."""
    settings = get_settings()
    origin_text = (
        "Un administrador de DaymStock ha generado una clave temporal para restablecer tu contraseña."
        if generated_by_admin
        else "Recibimos una solicitud para restablecer la contraseña de tu cuenta en DaymStock."
    )
    subject = f"{settings.app_name} - Clave temporal de recuperación"
    plain_body = (
        f"Hola {user_name},\n\n"
        f"{origin_text}\n\n"
        f"Clave temporal: {token}\n"
        f"Enlace directo: {reset_url}\n\n"
        f"Esta clave expira en {expires_minutes} minutos y solo puede usarse una vez. "
        "Al iniciar sesión con la clave temporal, la plataforma te pedirá crear una nueva contraseña.\n"
    )
    html_body = build_reset_email_html(
        app_name=settings.app_name,
        user_name=user_name,
        token=token,
        reset_url=reset_url,
        expires_minutes=expires_minutes,
        generated_by_admin=generated_by_admin,
    )

    if not settings.smtp_configured:
        logger.info(
            "SMTP no configurado. Clave de recuperación para %s: %s (URL: %s)",
            to_email,
            token,
            reset_url,
        )
        return (
            False,
            "SMTP no configurado. Configura las variables SMTP_* en .env para enviar correos reales.",
        )

    sender = settings.smtp_from_email.strip() or settings.smtp_username.strip() or "no-reply@daymstock.com"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        return True, "Correo enviado correctamente."
    except Exception as exc:
        logger.exception("Error enviando correo de recuperación a %s", to_email)
        return False, f"Error al enviar correo: {exc}"
