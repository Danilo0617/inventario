from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.inventory import (
    Almacen,
    Categoria,
    Cliente,
    Persona,
    Producto,
    Role,
    TipoMovimiento,
    UnidadMedida,
    Usuario,
)

DEFAULT_CATEGORIAS: tuple[tuple[str, str, str], ...] = (
    ("MAR", "Mármoles", "Planchas, losas y cortes de mármol natural"),
    ("CUA", "Cuarzos", "Planchas, losas y cortes de cuarzo"),
    ("GRA", "Granitos", "Planchas, losas y cortes de granito natural"),
    ("MON", "Monostratos", "Baldosas y losetas monostrato de grano de mármol y piedra"),
    ("LAV", "Lavamanos y Ovalines", "Lavamanos de sobreponer, bajo cubierta, pedestal y muebles"),
    ("SAN", "Inodoros y Sanitarios", "Sanitarios, inodoros de una o dos piezas, mingitorios y bidés"),
    ("GRI", "Grifería y Duchas", "Mezcladoras, llaves, regaderas, columnas de ducha y válvulas"),
    ("TIN", "Tinas y Cabinas", "Bañeras, tinas de hidromasaje, mamparas y platos de ducha"),
    ("ACC", "Accesorios de Baño", "Espejos, toalleros, dispensadores, portapapeles y repisas"),
    ("REV", "Porcelanatos y Revestimientos", "Pisos, azulejos, mosaicos y revestimientos de muro"),
    ("INS", "Pegamentos e Insumos", "Adhesivos, selladores, resinas, boquillas y materiales de instalación"),
)
LEGACY_PLACEHOLDER_CATEGORY_CODES = {"GEN", "MAT", "HER"}


def seed_initial_data(db: Session) -> None:
    """Inicializa catálogos base (roles, tipos, categorías, unidades, almacenes) y admin inicial."""
    roles_seed = [
        ("ADMON", "Admon", "Administrador con acceso total al sistema"),
        (
            "ENCARGADO",
            "Encargado",
            "Control total de inventario, ventas y reportes sin gestión de usuarios",
        ),
        ("EMPLEADO", "Empleado", "Operador de inventario y movimientos"),
        ("LECTOR", "Lector", "Consulta en modo solo lectura"),
    ]
    for codigo, nombre, descripcion in roles_seed:
        if db.scalar(select(Role).where(Role.codigo == codigo)) is None:
            db.add(Role(codigo=codigo, nombre=nombre, descripcion=descripcion, permisos={}))
    db.flush()

    tipos_seed = [
        ("ENTRADA", "Entrada", 1, "Ingreso de mercancía al almacén"),
        ("SALIDA", "Salida", -1, "Egreso de mercancía del almacén"),
        ("AJUSTE", "Ajuste", 0, "Ajuste manual de inventario por conteo o corrección"),
        ("TRASLADO", "Traslado", 0, "Transferencia de mercancía entre almacenes"),
    ]
    for codigo, nombre, efecto, descripcion in tipos_seed:
        if db.scalar(select(TipoMovimiento).where(TipoMovimiento.codigo == codigo)) is None:
            db.add(
                TipoMovimiento(
                    codigo=codigo,
                    nombre=nombre,
                    efecto_stock=efecto,
                    descripcion=descripcion,
                )
            )
    db.flush()

    existing_cats = db.scalars(select(Categoria)).all()
    if existing_cats:
        existing_codes = {cat.codigo for cat in existing_cats}
        products_count = db.scalar(select(func.count(Producto.id))) or 0
        if existing_codes.issubset(LEGACY_PLACEHOLDER_CATEGORY_CODES) and products_count == 0:
            for cat in existing_cats:
                db.delete(cat)
            db.flush()
            existing_cats = []

    if not existing_cats:
        db.add_all(
            [
                Categoria(codigo=codigo, nombre=nombre, descripcion=descripcion)
                for codigo, nombre, descripcion in DEFAULT_CATEGORIAS
            ]
        )
        db.flush()

    if (db.scalar(select(func.count(UnidadMedida.id))) or 0) == 0:
        db.add_all(
            [
                UnidadMedida(
                    codigo="UND", nombre="Unidad", abreviatura="u", permite_decimales=False
                ),
                UnidadMedida(
                    codigo="CAJA", nombre="Caja", abreviatura="cja", permite_decimales=False
                ),
                UnidadMedida(
                    codigo="M2", nombre="Metro cuadrado", abreviatura="m²", permite_decimales=True
                ),
                UnidadMedida(
                    codigo="KG", nombre="Kilogramo", abreviatura="kg", permite_decimales=True
                ),
            ]
        )
        db.flush()

    if (db.scalar(select(func.count(Almacen.id))) or 0) == 0:
        db.add_all(
            [
                Almacen(
                    codigo="PRIN",
                    nombre="Principal",
                    direccion="Bodega Principal",
                    es_principal=True,
                ),
                Almacen(
                    codigo="SEC",
                    nombre="Secundario",
                    direccion="Bodega Secundaria",
                    es_principal=False,
                ),
                Almacen(
                    codigo="SHOW",
                    nombre="Showroom",
                    direccion="Sala de Exhibición",
                    es_principal=False,
                ),
            ]
        )
        db.flush()

    if (db.scalar(select(func.count(Usuario.id))) or 0) == 0:
        admon_role = db.scalar(select(Role).where(Role.nombre == "Admon"))
        if admon_role is not None:
            persona = Persona(
                tipo_persona="NATURAL",
                tipo_documento="INTERNO",
                numero_documento="ADM-0001",
                nombres="Administrador",
                apellidos="Principal",
                email="admin@daymstock.com",
            )
            db.add(persona)
            db.flush()
            db.add(
                Usuario(
                    persona_id=persona.id,
                    rol_id=admon_role.id,
                    username="admin",
                    password_hash=hash_password("123456"),
                    must_change_password=False,
                    bloqueado=False,
                    activo=True,
                )
            )
            db.flush()

    if db.scalar(select(Cliente).where(Cliente.codigo == "CF")) is None:
        cf_persona = db.scalar(
            select(Persona).where(
                Persona.tipo_documento == "NIT",
                Persona.numero_documento == "CF",
            )
        )
        if cf_persona is None:
            cf_persona = Persona(
                tipo_persona="NATURAL",
                tipo_documento="NIT",
                numero_documento="CF",
                nombres="Consumidor",
                apellidos="Final",
                direccion="Ciudad",
                activo=True,
            )
            db.add(cf_persona)
            db.flush()

        db.add(
            Cliente(
                persona_id=cf_persona.id,
                codigo="CF",
                limite_credito=0,
                dias_credito=0,
                notas="Cliente predeterminado para ventas de mostrador",
                activo=True,
            )
        )

    db.commit()
