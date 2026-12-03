# DaymStock Inventario (Python Edition)

Sistema de gestión de inventario migrado íntegramente a **Python** con **FastAPI**, **Jinja2 + HTMX + Tailwind CSS**, **SQLAlchemy 2.0** y **Alembic**.

## Stack Tecnológico

- **Backend y APIs REST:** FastAPI + Pydantic v2 + Swagger/OpenAPI automático (`/docs`)
- **Interfaz Web:** Jinja2 + HTMX + Tailwind CSS + Lucide Icons
- **Base de datos y ORM:** SQLAlchemy 2.0 + Alembic (compatible con **SQLite** local y **PostgreSQL / Supabase**)
- **Autenticación y Seguridad:** Argon2 (`pwdlib`) + JWT (`PyJWT`) en Bearer Token y cookie `HttpOnly`
- **Exportación de Reportes:** `ReportLab` (PDF) y `OpenPyXL` (Excel `.xlsx`)
- **Pruebas:** `pytest` + `httpx`

---

## Instalación y Arranque Local

1. **Crear y activar entorno virtual (Windows PowerShell):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Instalar dependencias:**
   ```powershell
   pip install -r requirements.txt
   ```
   *(O con `uv`: `uv pip install --python .venv\Scripts\python.exe -r requirements.txt`)*

3. **Configurar variables de entorno:**
   Copia `.env.example` a `.env` (por defecto ya usa `DATABASE_URL=sqlite:///./inventario.db`):
   ```env
   APP_NAME=DaymStock Inventario
   SECRET_KEY=cambia-esta-clave-secreta-en-produccion
   DATABASE_URL=sqlite:///./inventario.db
   APP_BASE_URL=http://127.0.0.1:8000
   RESET_TOKEN_EXPIRE_MINUTES=30
   # Opcional para envío real de correos de recuperación:
   SMTP_HOST=
   SMTP_PORT=587
   SMTP_USERNAME=
   SMTP_PASSWORD=
   SMTP_FROM_EMAIL=
   SMTP_USE_TLS=true
   ```

4. **Ejecutar el servidor:**
   ```powershell
   uvicorn app.main:app --reload
   ```

5. **Accesos:**
   - **Aplicación Web:** http://127.0.0.1:8000
   - **Documentación interactiva API (Swagger):** http://127.0.0.1:8000/docs
   - **Healthcheck:** http://127.0.0.1:8000/health
   - **Usuario administrador inicial:** `admin@daymstock.com` / `123456`

---

## Conexión a PostgreSQL / Supabase y Migraciones

Para usar tu base de datos PostgreSQL de Supabase, cambia `DATABASE_URL` en `.env`:

```env
DATABASE_URL=postgresql+psycopg://postgres:TU_PASSWORD@db.TU_PROJECT_REF.supabase.co:5432/postgres?sslmode=require
```

Para ejecutar migraciones con Alembic:

```powershell
alembic upgrade head
```

> Nota: Si ya tienes usuarios previos en `app_users` con contraseñas en texto plano heredadas de la versión anterior, el sistema las valida y las migra automáticamente a hash **Argon2** en su primer inicio de sesión.

---

## Recuperación de Contraseña con Token Temporal

- **Autoservicio (`/forgot-password` y `/reset-password`):** El cambio de contraseña se realiza únicamente mediante el flujo de recuperación con clave temporal (expira en `RESET_TOKEN_EXPIRE_MINUTES`, 30 min por defecto). Al iniciar sesión con esa clave, la plataforma bloquea el acceso a los módulos hasta definir la nueva contraseña en `/change-password`.
- **Desde Administración (`/admin`):** El administrador (`Admon`) no asigna contraseñas directamente; en su lugar puede generar una clave temporal para cualquier usuario desde el botón de llave en la tabla de usuarios, copiar la clave o enlace directo y enviarla por correo.
- **Envío de correo (SMTP):** Configura `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` y `SMTP_FROM_EMAIL` en `.env` para enviar correos reales. Si `SMTP_HOST` está vacío en desarrollo (`APP_ENV=development`), la clave se muestra en pantalla para facilitar pruebas locales.

---

## Pruebas Automatizadas

```powershell
pytest -v
```
