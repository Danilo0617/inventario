CREATE TABLE IF NOT EXISTS detalle_facturas (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    factura_id           BIGINT         NOT NULL,
    producto_id          BIGINT         NOT NULL,
    descripcion          VARCHAR(255)   NOT NULL,
    cantidad             NUMERIC(14, 3) NOT NULL,
    precio_unitario      NUMERIC(14, 2) NOT NULL,
    descuento            NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuesto_porcentaje  NUMERIC(5, 2)  NOT NULL DEFAULT 0.00,
    impuesto_monto       NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    subtotal             NUMERIC(14, 2) NOT NULL,
    total_linea          NUMERIC(14, 2) NOT NULL,
    creado_en            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_detalle_facturas PRIMARY KEY (id),
    -- Relaciones N:1
    CONSTRAINT fk_detalle_facturas_encabezado FOREIGN KEY (factura_id)
        REFERENCES encabezado_facturas (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_detalle_facturas_productos FOREIGN KEY (producto_id)
        REFERENCES productos (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Validaciones
    CONSTRAINT ck_detalle_facturas_cantidad CHECK (cantidad > 0),
    CONSTRAINT ck_detalle_facturas_montos CHECK (
        precio_unitario >= 0 AND
        descuento >= 0 AND
        impuesto_porcentaje >= 0 AND
        impuesto_porcentaje <= 100 AND
        impuesto_monto >= 0 AND
        subtotal >= 0 AND
        total_linea >= 0
    )
);

CREATE INDEX IF NOT EXISTS idx_detalle_facturas_factura_id ON detalle_facturas (factura_id);
CREATE INDEX IF NOT EXISTS idx_detalle_facturas_producto_id ON detalle_facturas (producto_id);
