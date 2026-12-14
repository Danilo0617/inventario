CREATE TABLE IF NOT EXISTS productos (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY,
    categoria_id         BIGINT         NOT NULL,
    unidad_medida_id     BIGINT         NOT NULL,
    sku                  VARCHAR(50)    NOT NULL,
    codigo_barras        VARCHAR(60),
    nombre               VARCHAR(150)   NOT NULL,
    descripcion          TEXT,
    costo_unitario       NUMERIC(14, 4) NOT NULL DEFAULT 0.0000,
    precio_venta         NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    impuesto_porcentaje  NUMERIC(5, 2)  NOT NULL DEFAULT 0.00,
    stock_minimo         NUMERIC(14, 3) NOT NULL DEFAULT 0.000,
    stock_maximo         NUMERIC(14, 3),
    activo               BOOLEAN        NOT NULL DEFAULT TRUE,
    creado_en            TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    actualizado_en       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_productos PRIMARY KEY (id),
    -- Relaciones N:1 con catálogo
    CONSTRAINT fk_productos_categorias FOREIGN KEY (categoria_id)
        REFERENCES categorias (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_productos_unidades_medida FOREIGN KEY (unidad_medida_id)
        REFERENCES unidades_medida (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Restricciones de unicidad
    CONSTRAINT uq_productos_sku           UNIQUE (sku),
    CONSTRAINT uq_productos_codigo_barras UNIQUE (codigo_barras),
    -- Validaciones
    CONSTRAINT ck_productos_costo        CHECK (costo_unitario >= 0),
    CONSTRAINT ck_productos_precio       CHECK (precio_venta >= 0),
    CONSTRAINT ck_productos_impuesto     CHECK (impuesto_porcentaje >= 0 AND impuesto_porcentaje <= 100),
    CONSTRAINT ck_productos_stock_minimo CHECK (stock_minimo >= 0),
    CONSTRAINT ck_productos_stock_maximo CHECK (stock_maximo IS NULL OR stock_maximo >= stock_minimo)
);

CREATE INDEX IF NOT EXISTS idx_productos_categoria_id ON productos (categoria_id);
CREATE INDEX IF NOT EXISTS idx_productos_unidad_medida_id ON productos (unidad_medida_id);
CREATE INDEX IF NOT EXISTS idx_productos_nombre ON productos (nombre);
