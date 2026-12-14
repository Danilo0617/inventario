CREATE TABLE IF NOT EXISTS personas (
    id                BIGINT GENERATED ALWAYS AS IDENTITY,
    tipo_persona      VARCHAR(20)  NOT NULL,
    tipo_documento    VARCHAR(20)  NOT NULL,
    numero_documento  VARCHAR(30)  NOT NULL,
    nombres           VARCHAR(100),
    apellidos         VARCHAR(100),
    razon_social      VARCHAR(150),
    email             VARCHAR(150),
    telefono          VARCHAR(30),
    direccion         TEXT,
    activo            BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_personas PRIMARY KEY (id),
    -- Restricciones de unicidad
    CONSTRAINT uq_personas_documento UNIQUE (tipo_documento, numero_documento),
    CONSTRAINT uq_personas_email     UNIQUE (email),
    -- Validaciones de negocio
    CONSTRAINT ck_personas_tipo CHECK (tipo_persona IN ('NATURAL', 'JURIDICA')),
    CONSTRAINT ck_personas_identidad CHECK (
        (tipo_persona = 'NATURAL'  AND nombres IS NOT NULL) OR
        (tipo_persona = 'JURIDICA' AND razon_social IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_personas_numero_documento ON personas (numero_documento);
