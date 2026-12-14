CREATE TABLE IF NOT EXISTS detalle_ordenes_compra (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    orden_compra_id      BIGINT         NOT NULL,
    producto_id          BIGINT         NOT NULL,
    cantidad_solicitada  NUMERIC(14, 3) NOT NULL,
    cantidad_recibida    NUMERIC(14, 3) NOT NULL DEFAULT 0.000,
    costo_unitario       NUMERIC(14, 4) NOT NULL,
    descuento            NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuesto_porcentaje  NUMERIC(5, 2)  NOT NULL DEFAULT 0.00,
    subtotal             NUMERIC(14, 2) NOT NULL,
    creado_en            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_detalle_ordenes_compra PRIMARY KEY (id),
    -- Relaciones N:1
    CONSTRAINT fk_detalle_oc_ordenes_compra FOREIGN KEY (orden_compra_id)
        REFERENCES ordenes_compra (id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_detalle_oc_productos FOREIGN KEY (producto_id)
        REFERENCES productos (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Evitar líneas duplicadas del mismo producto en la misma orden
    CONSTRAINT uq_detalle_oc_orden_producto UNIQUE (orden_compra_id, producto_id),
    -- Validaciones
    CONSTRAINT ck_detalle_oc_cantidades CHECK (
        cantidad_solicitada > 0 AND
        cantidad_recibida >= 0 AND
        cantidad_recibida <= cantidad_solicitada
    ),
    CONSTRAINT ck_detalle_oc_montos CHECK (
        costo_unitario >= 0 AND
        descuento >= 0 AND
        impuesto_porcentaje >= 0 AND
        impuesto_porcentaje <= 100 AND
        subtotal >= 0
    )
);

CREATE INDEX IF NOT EXISTS idx_detalle_oc_producto_id ON detalle_ordenes_compra (producto_id);
