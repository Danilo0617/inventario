CREATE TABLE IF NOT EXISTS usuarios (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    persona_id      BIGINT       NOT NULL,
    rol_id          BIGINT       NOT NULL,
    username        VARCHAR(50)  NOT NULL,
    password_hash   TEXT         NOT NULL,
    ultimo_acceso   TIMESTAMPTZ,
    bloqueado       BOOLEAN      NOT NULL DEFAULT FALSE,
    activo          BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_usuarios PRIMARY KEY (id),
    -- Relación 1:1 con personas
    CONSTRAINT fk_usuarios_personas FOREIGN KEY (persona_id)
        REFERENCES personas (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT uq_usuarios_persona_id UNIQUE (persona_id),
    -- Relación N:1 con roles
    CONSTRAINT fk_usuarios_roles FOREIGN KEY (rol_id)
        REFERENCES roles (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    -- Unicidad de usuario
    CONSTRAINT uq_usuarios_username UNIQUE (username)
);

CREATE INDEX IF NOT EXISTS idx_usuarios_rol_id ON usuarios (rol_id);
