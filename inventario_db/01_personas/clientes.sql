CREATE TABLE IF NOT EXISTS clientes (
    id              BIGINT GENERATED ALWAYS AS IDENTITY,
    persona_id      BIGINT         NOT NULL,
    codigo          VARCHAR(30)    NOT NULL,
    limite_credito  NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    dias_credito    SMALLINT       NOT NULL DEFAULT 0,
    notas           TEXT,
    activo          BOOLEAN        NOT NULL DEFAULT TRUE,
    creado_en       TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    actualizado_en  TIMESTAMPTZ    NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_clientes PRIMARY KEY (id),
    -- Relación 1:1 con personas
    CONSTRAINT fk_clientes_personas FOREIGN KEY (persona_id)
        REFERENCES personas (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT uq_clientes_persona_id UNIQUE (persona_id),
    -- Unicidad de código interno
    CONSTRAINT uq_clientes_codigo UNIQUE (codigo),
    -- Validaciones
    CONSTRAINT ck_clientes_limite_credito CHECK (limite_credito >= 0),
    CONSTRAINT ck_clientes_dias_credito   CHECK (dias_credito >= 0)
);
