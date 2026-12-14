CREATE TABLE IF NOT EXISTS encabezado_facturas (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY,
    serie              VARCHAR(15)    NOT NULL,
    numero_factura     VARCHAR(30)    NOT NULL,
    orden_venta_id     BIGINT,
    cliente_id         BIGINT         NOT NULL,
    usuario_id         BIGINT         NOT NULL,
    fecha_emision      TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    fecha_vencimiento  DATE,
    metodo_pago        VARCHAR(30)    NOT NULL DEFAULT 'EFECTIVO',
    estado             VARCHAR(20)    NOT NULL DEFAULT 'EMITIDA',
    subtotal           NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuestos          NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    descuento          NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    total              NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    observaciones      TEXT,
    creado_en          TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    actualizado_en     TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_encabezado_facturas PRIMARY KEY (id),
    -- Restricciones de unicidad
    CONSTRAINT uq_encabezado_facturas_serie_numero UNIQUE (serie, numero_factura),
    CONSTRAINT uq_encabezado_facturas_orden_venta  UNIQUE (orden_venta_id),
    -- Relaciones
    CONSTRAINT fk_encabezado_facturas_ordenes_venta FOREIGN KEY (orden_venta_id)
        REFERENCES ordenes_venta (id)
        ON UPDATE CASCADE
        ON DELETE SET NULL,
    CONSTRAINT fk_encabezado_facturas_clientes FOREIGN KEY (cliente_id)
        REFERENCES clientes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_encabezado_facturas_usuarios FOREIGN KEY (usuario_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Validaciones
    CONSTRAINT ck_encabezado_facturas_metodo_pago CHECK (metodo_pago IN ('EFECTIVO', 'TARJETA', 'TRANSFERENCIA', 'CREDITO', 'OTRO')),
    CONSTRAINT ck_encabezado_facturas_estado      CHECK (estado IN ('EMITIDA', 'PAGADA', 'PARCIAL', 'ANULADA')),
    CONSTRAINT ck_encabezado_facturas_montos      CHECK (subtotal >= 0 AND impuestos >= 0 AND descuento >= 0 AND total >= 0)
);

CREATE INDEX IF NOT EXISTS idx_encabezado_facturas_cliente_id ON encabezado_facturas (cliente_id);
CREATE INDEX IF NOT EXISTS idx_encabezado_facturas_usuario_id ON encabezado_facturas (usuario_id);
CREATE INDEX IF NOT EXISTS idx_encabezado_facturas_fecha_emision ON encabezado_facturas (fecha_emision DESC);
