-- 0006: alternativas de diseño por proyecto (RF-19). La configuración (equipos, cantidades, precios y accesorios)
-- se guarda como JSON validado por el motor; cada cambio queda en audit_log.
CREATE TABLE alternatives (
    id           TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL REFERENCES projects (id),
    name         TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    config_json  TEXT NOT NULL,
    recommended  INTEGER NOT NULL DEFAULT 0 CHECK (recommended IN (0, 1)),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    UNIQUE (project_id, name)
);
CREATE INDEX idx_alternatives_project ON alternatives (project_id);
-- A lo sumo una alternativa recomendada por proyecto.
CREATE UNIQUE INDEX idx_alternatives_recommended ON alternatives (project_id) WHERE recommended = 1;
