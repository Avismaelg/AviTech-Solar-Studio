-- 0004: geometría de superficies (RF-07) y catálogo trazable de equipos (RF-08).

-- Coordenadas en metros, en el plano de la superficie (no proyección horizontal). Polígonos en JSON [[x, y], ...].
CREATE TABLE surfaces (
    id               TEXT PRIMARY KEY,
    project_id       TEXT NOT NULL REFERENCES projects (id),
    name             TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    outline_json     TEXT NOT NULL,
    tilt_deg         REAL CHECK (tilt_deg IS NULL OR (tilt_deg >= 0 AND tilt_deg <= 90)),
    azimuth_deg      REAL CHECK (azimuth_deg IS NULL OR (azimuth_deg >= 0 AND azimuth_deg < 360)),
    height_m         REAL CHECK (height_m IS NULL OR height_m >= 0),
    edge_setback_m   REAL NOT NULL DEFAULT 0 CHECK (edge_setback_m >= 0),
    structure_status TEXT NOT NULL DEFAULT 'pending_validation' CHECK (structure_status IN ('pending_validation')),
    provenance       TEXT NOT NULL CHECK (provenance IN ('measured', 'documentary', 'estimated')),
    notes            TEXT,
    created_at       TEXT NOT NULL
);
CREATE INDEX idx_surfaces_project ON surfaces (project_id);

CREATE TABLE surface_exclusions (
    id           TEXT PRIMARY KEY,
    surface_id   TEXT NOT NULL REFERENCES surfaces (id),
    kind         TEXT NOT NULL CHECK (kind IN ('obstacle', 'excluded_zone', 'walkway')),
    polygon_json TEXT NOT NULL,
    height_m     REAL CHECK (height_m IS NULL OR height_m >= 0),
    notes        TEXT,
    created_at   TEXT NOT NULL
);
CREATE INDEX idx_surface_exclusions_surface ON surface_exclusions (surface_id);

-- Catálogo global (no pertenece a un proyecto). Cada cambio de ficha es una revisión nueva e inmutable.
CREATE TABLE equipment (
    id           TEXT PRIMARY KEY,
    category     TEXT NOT NULL CHECK (category IN ('pv_module', 'inverter', 'battery', 'protection')),
    manufacturer TEXT NOT NULL CHECK (length(manufacturer) BETWEEN 1 AND 200),
    model        TEXT NOT NULL CHECK (length(model) BETWEEN 1 AND 200),
    created_at   TEXT NOT NULL,
    UNIQUE (category, manufacturer, model)
);

CREATE TABLE equipment_revisions (
    equipment_id      TEXT NOT NULL REFERENCES equipment (id),
    revision          INTEGER NOT NULL CHECK (revision >= 1),
    params_json       TEXT NOT NULL,
    source            TEXT NOT NULL CHECK (length(source) >= 1),
    datasheet_relpath TEXT,
    datasheet_sha256  TEXT CHECK (datasheet_sha256 IS NULL OR length(datasheet_sha256) = 64),
    change_reason     TEXT,
    recorded_at       TEXT NOT NULL,
    PRIMARY KEY (equipment_id, revision),
    CHECK ((datasheet_relpath IS NULL) = (datasheet_sha256 IS NULL))
);

CREATE TRIGGER equipment_revisions_no_update BEFORE UPDATE ON equipment_revisions
BEGIN SELECT RAISE(ABORT, 'equipment_revisions is append-only'); END;
CREATE TRIGGER equipment_revisions_no_delete BEFORE DELETE ON equipment_revisions
BEGIN SELECT RAISE(ABORT, 'equipment_revisions is append-only'); END;
