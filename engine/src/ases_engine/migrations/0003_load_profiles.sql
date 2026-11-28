-- 0003: perfiles de carga (RF-05).
-- Ventanas horarias de uso por carga para el perfil estimado de día tipo (JSON: [{"from":"HH:MM","to":"HH:MM"}]).
ALTER TABLE loads ADD COLUMN operating_windows TEXT;

-- Perfil medido importado de CSV. Los puntos se guardan como energía por intervalo, en UTC, con inicio de intervalo.
CREATE TABLE load_profiles (
    id                   TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL REFERENCES projects (id),
    name                 TEXT NOT NULL,
    timezone             TEXT NOT NULL,
    resolution_minutes   INTEGER NOT NULL CHECK (resolution_minutes IN (5, 10, 15, 30, 60)),
    source_quantity      TEXT NOT NULL CHECK (source_quantity IN ('power', 'energy')),
    source_unit          TEXT NOT NULL,
    timestamp_convention TEXT NOT NULL CHECK (timestamp_convention IN ('interval_start', 'interval_end')),
    source_filename      TEXT NOT NULL,
    source_sha256        TEXT NOT NULL CHECK (length(source_sha256) = 64),
    provenance           TEXT NOT NULL CHECK (provenance IN ('measured', 'documentary')),
    created_at           TEXT NOT NULL
);
CREATE INDEX idx_load_profiles_project ON load_profiles (project_id);

CREATE TABLE load_profile_points (
    profile_id         TEXT NOT NULL REFERENCES load_profiles (id),
    interval_start_utc TEXT NOT NULL,
    energy_kwh         REAL NOT NULL CHECK (energy_kwh >= 0),
    PRIMARY KEY (profile_id, interval_start_utc)
) WITHOUT ROWID;
