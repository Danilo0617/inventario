CREATE TABLE IF NOT EXISTS roles (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    codigo          VARCHAR(30)  NOT NULL,
    nombre          VARCHAR(80)  NOT NULL,
    descripcion     TEXT,
    permisos        JSONB        NOT NULL DEFAULT '{}'::jsonb,
    activo          BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_roles PRIMARY KEY (id),
    -- Restricciones de unicidad
    CONSTRAINT uq_roles_codigo UNIQUE (codigo),
    CONSTRAINT uq_roles_nombre UNIQUE (nombre)
);
