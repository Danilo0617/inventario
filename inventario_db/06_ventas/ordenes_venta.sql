CREATE TABLE IF NOT EXISTS ordenes_venta (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    numero_orden    VARCHAR(30)    NOT NULL,
    cliente_id      BIGINT         NOT NULL,
    almacen_id      BIGINT         NOT NULL,
    usuario_id      BIGINT         NOT NULL,
    fecha_orden     TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    estado          VARCHAR(20)    NOT NULL DEFAULT 'BORRADOR',
    subtotal        NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuestos       NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    descuento       NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    total           NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    observaciones   TEXT,
    creado_en       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_ordenes_venta PRIMARY KEY (id),
    -- Unicidad de número de orden
    CONSTRAINT uq_ordenes_venta_numero UNIQUE (numero_orden),
    -- Relaciones N:1
    CONSTRAINT fk_ordenes_venta_clientes FOREIGN KEY (cliente_id)
        REFERENCES clientes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_ordenes_venta_almacenes FOREIGN KEY (almacen_id)
        REFERENCES almacenes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_ordenes_venta_usuarios FOREIGN KEY (usuario_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Validaciones
    CONSTRAINT ck_ordenes_venta_estado CHECK (estado IN ('BORRADOR', 'CONFIRMADA', 'DESPACHADA', 'FACTURADA', 'CANCELADA')),
    CONSTRAINT ck_ordenes_venta_montos CHECK (subtotal >= 0 AND impuestos >= 0 AND descuento >= 0 AND total >= 0)
);

CREATE INDEX IF NOT EXISTS idx_ordenes_venta_cliente_id ON ordenes_venta (cliente_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_venta_almacen_id ON ordenes_venta (almacen_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_venta_usuario_id ON ordenes_venta (usuario_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_venta_fecha_orden ON ordenes_venta (fecha_orden DESC);
