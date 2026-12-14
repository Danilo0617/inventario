CREATE TABLE IF NOT EXISTS ordenes_compra (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY,
    numero_orden            VARCHAR(30)    NOT NULL,
    proveedor_id            BIGINT         NOT NULL,
    almacen_id              BIGINT         NOT NULL,
    usuario_id              BIGINT         NOT NULL,
    fecha_orden             TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    fecha_entrega_esperada  DATE,
    estado                  VARCHAR(20)    NOT NULL DEFAULT 'BORRADOR',
    subtotal                NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuestos               NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    descuento               NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    total                   NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    observaciones           TEXT,
    creado_en               TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    actualizado_en          TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_ordenes_compra PRIMARY KEY (id),
    -- Unicidad de número de orden
    CONSTRAINT uq_ordenes_compra_numero UNIQUE (numero_orden),
    -- Relaciones N:1
    CONSTRAINT fk_ordenes_compra_proveedores FOREIGN KEY (proveedor_id)
        REFERENCES proveedores (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_ordenes_compra_almacenes FOREIGN KEY (almacen_id)
        REFERENCES almacenes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_ordenes_compra_usuarios FOREIGN KEY (usuario_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Validaciones
    CONSTRAINT ck_ordenes_compra_estado CHECK (estado IN ('BORRADOR', 'EMITIDA', 'PARCIAL', 'RECIBIDA', 'CANCELADA')),
    CONSTRAINT ck_ordenes_compra_montos CHECK (subtotal >= 0 AND impuestos >= 0 AND descuento >= 0 AND total >= 0)
);

CREATE INDEX IF NOT EXISTS idx_ordenes_compra_proveedor_id ON ordenes_compra (proveedor_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_compra_almacen_id ON ordenes_compra (almacen_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_compra_usuario_id ON ordenes_compra (usuario_id);
CREATE INDEX IF NOT EXISTS idx_ordenes_compra_fecha_orden ON ordenes_compra (fecha_orden DESC);
