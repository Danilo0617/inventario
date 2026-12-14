CREATE TABLE IF NOT EXISTS tipos_movimiento (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    codigo          VARCHAR(30) NOT NULL,
    nombre          VARCHAR(60) NOT NULL,
    efecto_stock    SMALLINT    NOT NULL,
    descripcion     TEXT,
    activo          BOOLEAN     NOT NULL DEFAULT TRUE,
    creado_en       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_tipos_movimiento PRIMARY KEY (id),
    -- Restricciones de unicidad
    CONSTRAINT uq_tipos_movimiento_codigo UNIQUE (codigo),
    CONSTRAINT uq_tipos_movimiento_nombre UNIQUE (nombre),
    -- Validación: 1 entrada, -1 salida, 0 ajuste/traslado
    CONSTRAINT ck_tipos_movimiento_efecto CHECK (efecto_stock IN (-1, 0, 1))
);

INSERT INTO tipos_movimiento (codigo, nombre, efecto_stock, descripcion)
VALUES
    ('ENTRADA',  'Entrada',   1, 'Ingreso de mercancía al almacén'),
    ('SALIDA',   'Salida',   -1, 'Egreso de mercancía del almacén'),
    ('AJUSTE',   'Ajuste',    0, 'Ajuste manual de inventario por conteo o corrección'),
    ('TRASLADO', 'Traslado',  0, 'Transferencia de mercancía entre almacenes')
ON CONFLICT (codigo) DO NOTHING;
