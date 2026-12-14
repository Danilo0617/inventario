CREATE TABLE IF NOT EXISTS proveedores (
    id                      BIGINT GENERATED ALWAYS AS IDENTITY,
    persona_id              BIGINT       NOT NULL,
    codigo                  VARCHAR(30)  NOT NULL,
    nombre_contacto         VARCHAR(120),
    condicion_pago          VARCHAR(50),
    dias_entrega_estimados  SMALLINT     NOT NULL DEFAULT 0,
    notas                   TEXT,
    activo                  BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en               TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_proveedores PRIMARY KEY (id),
    -- Relación 1:1 con personas
    CONSTRAINT fk_proveedores_personas FOREIGN KEY (persona_id)
        REFERENCES personas (id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT uq_proveedores_persona_id UNIQUE (persona_id),
    -- Unicidad de código interno
    CONSTRAINT uq_proveedores_codigo UNIQUE (codigo),
    -- Validaciones
    CONSTRAINT ck_proveedores_dias_entrega CHECK (dias_entrega_estimados >= 0)
);
