CREATE TABLE IF NOT EXISTS unidades_medida (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY,
    codigo             VARCHAR(20) NOT NULL,
    nombre             VARCHAR(60) NOT NULL,
    abreviatura        VARCHAR(15) NOT NULL,
    permite_decimales  BOOLEAN     NOT NULL DEFAULT FALSE,
    activo             BOOLEAN     NOT NULL DEFAULT TRUE,
    creado_en          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    actualizado_en     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_unidades_medida PRIMARY KEY (id),
    -- Restricciones de unicidad
    CONSTRAINT uq_unidades_medida_codigo UNIQUE (codigo),
    CONSTRAINT uq_unidades_medida_nombre UNIQUE (nombre)
);
