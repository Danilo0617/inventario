CREATE TABLE IF NOT EXISTS stock (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    almacen_id           BIGINT         NOT NULL,
    producto_id          BIGINT         NOT NULL,
    cantidad_disponible  NUMERIC(14, 3) NOT NULL DEFAULT 0.000,
    cantidad_reservada   NUMERIC(14, 3) NOT NULL DEFAULT 0.000,
    costo_promedio       NUMERIC(14, 4) NOT NULL DEFAULT 0.0000,
    ubicacion_fisica     VARCHAR(50),
    actualizado_en       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_stock PRIMARY KEY (id),
    -- Relaciones N:1 con almacenes y productos
    CONSTRAINT fk_stock_almacenes FOREIGN KEY (almacen_id)
        REFERENCES almacenes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_stock_productos FOREIGN KEY (producto_id)
        REFERENCES productos (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Unicidad de producto por almacén
    CONSTRAINT uq_stock_almacen_producto UNIQUE (almacen_id, producto_id),
    -- Validaciones
    CONSTRAINT ck_stock_cantidad_disponible CHECK (cantidad_disponible >= 0),
    CONSTRAINT ck_stock_cantidad_reservada  CHECK (cantidad_reservada >= 0),
    CONSTRAINT ck_stock_costo_promedio      CHECK (costo_promedio >= 0)
);

CREATE INDEX IF NOT EXISTS idx_stock_producto_id ON stock (producto_id);
