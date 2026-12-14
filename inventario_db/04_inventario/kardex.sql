CREATE TABLE IF NOT EXISTS kardex (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY,
    almacen_id          BIGINT         NOT NULL,
    producto_id         BIGINT         NOT NULL,
    tipo_movimiento_id  BIGINT         NOT NULL,
    usuario_id          BIGINT         NOT NULL,
    fecha_movimiento    TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    cantidad            NUMERIC(14, 3) NOT NULL,
    costo_unitario      NUMERIC(14, 4) NOT NULL DEFAULT 0.0000,
    costo_total         NUMERIC(16, 4) NOT NULL DEFAULT 0.0000,
    stock_anterior      NUMERIC(14, 3) NOT NULL,
    stock_posterior     NUMERIC(14, 3) NOT NULL,
    referencia_tipo     VARCHAR(50),
    referencia_id       BIGINT,
    observaciones       TEXT,
    creado_en           TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_kardex PRIMARY KEY (id),
    -- Relaciones N:1
    CONSTRAINT fk_kardex_almacenes FOREIGN KEY (almacen_id)
        REFERENCES almacenes (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_kardex_productos FOREIGN KEY (producto_id)
        REFERENCES productos (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_kardex_tipos_movimiento FOREIGN KEY (tipo_movimiento_id)
        REFERENCES tipos_movimiento (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_kardex_usuarios FOREIGN KEY (usuario_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Validaciones
    CONSTRAINT ck_kardex_cantidad        CHECK (cantidad <> 0),
    CONSTRAINT ck_kardex_costo_unitario  CHECK (costo_unitario >= 0),
    CONSTRAINT ck_kardex_stock_posterior CHECK (stock_posterior >= 0)
);

CREATE INDEX IF NOT EXISTS idx_kardex_almacen_producto_fecha ON kardex (almacen_id, producto_id, fecha_movimiento DESC);
CREATE INDEX IF NOT EXISTS idx_kardex_tipo_movimiento_id ON kardex (tipo_movimiento_id);
CREATE INDEX IF NOT EXISTS idx_kardex_usuario_id ON kardex (usuario_id);
CREATE INDEX IF NOT EXISTS idx_kardex_referencia ON kardex (referencia_tipo, referencia_id);
