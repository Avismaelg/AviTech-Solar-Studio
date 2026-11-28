-- 0001: Etapa 1 — proyectos (RF-01), evidencias y mediciones con procedencia (RF-03),
-- inventario de cargas (RF-05), ejecuciones de cálculo y auditoría (ERS Apéndice A).

CREATE TABLE projects (
    id                    TEXT PRIMARY KEY,
    name                  TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    client_name           TEXT NOT NULL CHECK (length(client_name) BETWEEN 1 AND 200),
    client_contact        TEXT,
    location_address      TEXT,
    location_municipality TEXT,
    location_province     TEXT,
    latitude              REAL CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude             REAL CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    objective             TEXT,
    responsible           TEXT,
    topology              TEXT CHECK (topology IS NULL OR topology IN ('on_grid', 'hybrid', 'off_grid')),
    state                 TEXT NOT NULL DEFAULT 'draft' CHECK (state IN (
                              'draft', 'survey_recorded', 'ready_for_calculation',
                              'calculated_preliminary', 'technical_review', 'approved')),
    revision              INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    duplicated_from       TEXT REFERENCES projects (id),
    archived_at           TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL
);
CREATE INDEX idx_projects_archived ON projects (archived_at);

CREATE TABLE evidence (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL REFERENCES projects (id),
    kind           TEXT NOT NULL CHECK (kind IN ('photo', 'plan', 'invoice', 'document')),
    original_name  TEXT NOT NULL,
    stored_relpath TEXT NOT NULL,
    sha256         TEXT NOT NULL CHECK (length(sha256) = 64),
    size_bytes     INTEGER NOT NULL CHECK (size_bytes > 0),
    media_type     TEXT NOT NULL CHECK (media_type IN ('application/pdf', 'image/jpeg', 'image/png')),
    description    TEXT,
    added_at       TEXT NOT NULL
);
CREATE INDEX idx_evidence_project ON evidence (project_id);

CREATE TABLE measurements (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects (id),
    parameter  TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_measurements_project ON measurements (project_id);

-- Historial inmutable: una corrección añade una versión y nunca sobrescribe (RF-03).
CREATE TABLE measurement_versions (
    measurement_id TEXT NOT NULL REFERENCES measurements (id),
    version        INTEGER NOT NULL CHECK (version >= 1),
    value_num      REAL,
    value_text     TEXT,
    unit           TEXT,
    measured_at    TEXT,
    method         TEXT,
    instrument     TEXT,
    operator       TEXT,
    provenance     TEXT NOT NULL CHECK (provenance IN ('measured', 'documentary', 'estimated', 'unknown')),
    unknown_reason TEXT,
    evidence_id    TEXT REFERENCES evidence (id),
    notes          TEXT,
    change_reason  TEXT,
    recorded_at    TEXT NOT NULL,
    PRIMARY KEY (measurement_id, version),
    CHECK (NOT (value_num IS NOT NULL AND value_text IS NOT NULL)),
    CHECK (provenance <> 'unknown' OR (value_num IS NULL AND value_text IS NULL AND unknown_reason IS NOT NULL)),
    CHECK (provenance = 'unknown' OR value_num IS NOT NULL OR value_text IS NOT NULL),
    CHECK (value_num IS NULL OR unit IS NOT NULL)
);

CREATE TRIGGER measurement_versions_no_update BEFORE UPDATE ON measurement_versions
BEGIN SELECT RAISE(ABORT, 'measurement_versions is append-only'); END;
CREATE TRIGGER measurement_versions_no_delete BEFORE DELETE ON measurement_versions
BEGIN SELECT RAISE(ABORT, 'measurement_versions is append-only'); END;

CREATE TABLE loads (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects (id),
    name                TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    power_w             REAL NOT NULL CHECK (power_w > 0),
    quantity            INTEGER NOT NULL CHECK (quantity >= 1),
    hours_per_day       REAL NOT NULL CHECK (hours_per_day >= 0 AND hours_per_day <= 24),
    utilization_factor  REAL CHECK (utilization_factor IS NULL OR (utilization_factor > 0 AND utilization_factor <= 1)),
    simultaneity_factor REAL CHECK (simultaneity_factor IS NULL OR (simultaneity_factor > 0 AND simultaneity_factor <= 1)),
    phase               TEXT CHECK (phase IS NULL OR phase IN ('L1', 'L2', 'L3', 'L1-L2', 'L2-L3', 'L1-L3', 'three_phase')),
    criticality         TEXT CHECK (criticality IS NULL OR criticality IN ('critical', 'essential', 'non_critical')),
    provenance          TEXT NOT NULL CHECK (provenance IN ('measured', 'documentary', 'estimated')),
    notes               TEXT,
    created_at          TEXT NOT NULL
);
CREATE INDEX idx_loads_project ON loads (project_id);

CREATE TABLE calc_runs (
    id             TEXT PRIMARY KEY,
    project_id     TEXT NOT NULL REFERENCES projects (id),
    method_id      TEXT NOT NULL,
    method_version TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    input_hash     TEXT NOT NULL CHECK (length(input_hash) = 64),
    status         TEXT NOT NULL CHECK (status IN ('valid', 'preliminary', 'not_computable')),
    result_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX idx_calc_runs_project ON calc_runs (project_id, method_id);

CREATE TABLE audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,
    actor      TEXT NOT NULL,
    entity     TEXT NOT NULL,
    entity_id  TEXT NOT NULL,
    operation  TEXT NOT NULL,
    old_value  TEXT,
    new_value  TEXT,
    reason     TEXT
);
CREATE INDEX idx_audit_entity ON audit_log (entity, entity_id);

CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
