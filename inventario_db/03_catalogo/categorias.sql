CREATE TABLE IF NOT EXISTS categorias (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY,
    categoria_padre_id  BIGINT,
    codigo              VARCHAR(30)  NOT NULL,
    nombre              VARCHAR(100) NOT NULL,
    descripcion         TEXT,
    activo              BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en           TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizado_en      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- Llave primaria
    CONSTRAINT pk_categorias PRIMARY KEY (id),
    -- Relación jerárquica opcional con la misma tabla
    CONSTRAINT fk_categorias_categoria_padre FOREIGN KEY (categoria_padre_id)
        REFERENCES categorias (id)
        ON UPDATE CASCADE
        ON DELETE SET NULL,
    -- Unicidad de código
    CONSTRAINT uq_categorias_codigo UNIQUE (codigo),
    -- Evitar auto-referencia directa
    CONSTRAINT ck_categorias_no_auto_padre CHECK (categoria_padre_id IS NULL OR categoria_padre_id <> id)
);

CREATE INDEX IF NOT EXISTS idx_categorias_padre_id ON categorias (categoria_padre_id);
