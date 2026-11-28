-- 0002: facturación (RF-04) y hallazgos del diagnóstico (RF-06, ERS Apéndice A «Ejecución / Hallazgo»).

-- El período se define por las fechas de lectura del medidor: días reales = current - previous.
CREATE TABLE invoices (
    id                    TEXT PRIMARY KEY,
    project_id            TEXT NOT NULL REFERENCES projects (id),
    previous_reading_date TEXT NOT NULL,
    current_reading_date  TEXT NOT NULL CHECK (current_reading_date > previous_reading_date),
    energy_kwh            REAL NOT NULL CHECK (energy_kwh >= 0),
    demand_kw             REAL CHECK (demand_kw IS NULL OR demand_kw >= 0),
    reading_type          TEXT CHECK (reading_type IS NULL OR reading_type IN ('actual', 'estimated_by_utility')),
    tariff_code           TEXT,
    charges_total         REAL CHECK (charges_total IS NULL OR charges_total >= 0),
    currency              TEXT CHECK (currency IS NULL OR length(currency) = 3),
    evidence_id           TEXT REFERENCES evidence (id),
    notes                 TEXT,
    created_at            TEXT NOT NULL,
    CHECK (charges_total IS NULL OR currency IS NOT NULL),
    UNIQUE (project_id, previous_reading_date, current_reading_date)
);
CREATE INDEX idx_invoices_project ON invoices (project_id, previous_reading_date);

CREATE TABLE findings (
    id               TEXT PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES calc_runs (id),
    project_id       TEXT NOT NULL REFERENCES projects (id),
    code             TEXT NOT NULL,
    severity         TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'blocking')),
    message          TEXT NOT NULL,
    cause            TEXT NOT NULL,
    evidence_request INTEGER NOT NULL CHECK (evidence_request IN (0, 1)),
    details_json     TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'superseded')),
    created_at       TEXT NOT NULL
);
CREATE INDEX idx_findings_project ON findings (project_id, status);
