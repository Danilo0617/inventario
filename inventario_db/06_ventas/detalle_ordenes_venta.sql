CREATE TABLE IF NOT EXISTS detalle_ordenes_venta (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    orden_venta_id       BIGINT         NOT NULL,
    producto_id          BIGINT         NOT NULL,
    cantidad             NUMERIC(14, 3) NOT NULL,
    precio_unitario      NUMERIC(14, 2) NOT NULL,
    descuento            NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuesto_porcentaje  NUMERIC(5, 2)  NOT NULL DEFAULT 0.00,
    subtotal             NUMERIC(14, 2) NOT NULL,
    creado_en            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_detalle_ordenes_venta PRIMARY KEY (id),
    -- Relaciones N:1
    CONSTRAINT fk_detalle_ov_ordenes_venta FOREIGN KEY (orden_venta_id)
        REFERENCES ordenes_venta (id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_detalle_ov_productos FOREIGN KEY (producto_id)
        REFERENCES productos (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Evitar líneas duplicadas del mismo producto en la misma orden
    CONSTRAINT uq_detalle_ov_orden_producto UNIQUE (orden_venta_id, producto_id),
    -- Validaciones
    CONSTRAINT ck_detalle_ov_cantidad CHECK (cantidad > 0),
    CONSTRAINT ck_detalle_ov_montos CHECK (
        precio_unitario >= 0 AND
        descuento >= 0 AND
        impuesto_porcentaje >= 0 AND
        impuesto_porcentaje <= 100 AND
        subtotal >= 0
    )
);

CREATE INDEX IF NOT EXISTS idx_detalle_ov_producto_id ON detalle_ordenes_venta (producto_id);
