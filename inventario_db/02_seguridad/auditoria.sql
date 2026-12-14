CREATE TABLE IF NOT EXISTS auditoria (
    id                BIGINT GENERATED ALWAYS AS IDENTITY,
    usuario_id        BIGINT,
    tabla_afectada    VARCHAR(100) NOT NULL,
    registro_id       BIGINT,
    accion            VARCHAR(20)  NOT NULL,
    datos_anteriores  JSONB,
    datos_nuevos      JSONB,
    ip_origen         INET,
    user_agent        TEXT,
    creado_en         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_auditoria PRIMARY KEY (id),
    -- Relación N:1 opcional con usuarios
    CONSTRAINT fk_auditoria_usuarios FOREIGN KEY (usuario_id)
        REFERENCES usuarios (id)
        ON UPDATE CASCADE
        ON DELETE SET NULL,
    -- Validaciones
    CONSTRAINT ck_auditoria_accion CHECK (accion IN ('INSERT', 'UPDATE', 'DELETE', 'LOGIN', 'LOGOUT', 'OTRO'))
);

CREATE INDEX IF NOT EXISTS idx_auditoria_usuario_id ON auditoria (usuario_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_tabla_registro ON auditoria (tabla_afectada, registro_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_creado_en ON auditoria (creado_en DESC);
