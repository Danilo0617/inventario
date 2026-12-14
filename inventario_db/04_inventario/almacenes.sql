CREATE TABLE IF NOT EXISTS almacenes (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    responsable_id  BIGINT,
    codigo          VARCHAR(30)  NOT NULL,
    nombre          VARCHAR(100) NOT NULL,
    direccion       TEXT,
    telefono        VARCHAR(30),
    es_principal    BOOLEAN      NOT NULL DEFAULT FALSE,
    activo          BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_almacenes PRIMARY KEY (id),
    -- Relación N:1 opcional con usuarios
    CONSTRAINT fk_almacenes_usuarios FOREIGN KEY (responsable_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE SET NULL,
    -- Restricciones de unicidad
    CONSTRAINT uq_almacenes_codigo UNIQUE (codigo),
    CONSTRAINT uq_almacenes_nombre UNIQUE (nombre)
);

CREATE INDEX IF NOT EXISTS idx_almacenes_responsable_id ON almacenes (responsable_id);
