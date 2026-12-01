-- 0005: datos meteorológicos importados (RF-16).
-- Un conjunto solo se guarda si está completo (año típico de 8760 h o serie horaria contigua); no se rellenan huecos.
CREATE TABLE weather_datasets (
    id                    TEXT PRIMARY KEY,
    project_id            TEXT NOT NULL REFERENCES projects (id),
    name                  TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    file_format           TEXT NOT NULL CHECK (file_format IN ('epw', 'csv')),
    kind                  TEXT NOT NULL CHECK (kind IN ('typical_year', 'historical')),
    source_description    TEXT NOT NULL CHECK (length(source_description) BETWEEN 1 AND 1000),
    latitude_deg          REAL NOT NULL CHECK (latitude_deg BETWEEN -90 AND 90),
    longitude_deg         REAL NOT NULL CHECK (longitude_deg BETWEEN -180 AND 180),
    elevation_m           REAL NOT NULL,
    utc_offset_hours      REAL NOT NULL CHECK (utc_offset_hours BETWEEN -14 AND 14),
    timezone              TEXT,
    timestamp_convention  TEXT NOT NULL CHECK (timestamp_convention IN ('interval_start', 'interval_end')),
    nominal_year          INTEGER,
    interval_count        INTEGER NOT NULL CHECK (interval_count > 0),
    source_filename       TEXT NOT NULL,
    source_sha256         TEXT NOT NULL CHECK (length(source_sha256) = 64),
    provenance            TEXT NOT NULL CHECK (provenance IN ('measured', 'documentary')),
    created_at            TEXT NOT NULL
);
CREATE INDEX idx_weather_datasets_project ON weather_datasets (project_id);

-- Valores medios del intervalo horario que empieza en interval_start_utc.
CREATE TABLE weather_points (
    dataset_id         TEXT NOT NULL REFERENCES weather_datasets (id),
    interval_start_utc TEXT NOT NULL,
    ghi_w_m2           REAL NOT NULL CHECK (ghi_w_m2 >= 0),
    dni_w_m2           REAL NOT NULL CHECK (dni_w_m2 >= 0),
    dhi_w_m2           REAL NOT NULL CHECK (dhi_w_m2 >= 0),
    temp_air_c         REAL NOT NULL,
    wind_speed_m_s     REAL NOT NULL CHECK (wind_speed_m_s >= 0),
    PRIMARY KEY (dataset_id, interval_start_utc)
) WITHOUT ROWID;

CREATE TRIGGER weather_points_no_update BEFORE UPDATE ON weather_points
BEGIN SELECT RAISE(ABORT, 'weather_points is append-only'); END;
CREATE TRIGGER weather_points_no_delete BEFORE DELETE ON weather_points
BEGIN SELECT RAISE(ABORT, 'weather_points is append-only'); END;
