-- 0007: trazabilidad (RF-21) e informes (RF-20).
-- Cada ejecución guarda la orden y los parámetros que la produjeron, la revisión del proyecto y las versiones de las
-- reglas: así puede recalcularse para saber si sigue vigente. Las ejecuciones anteriores quedan sin estos datos
-- («no verificables»).
ALTER TABLE calc_runs ADD COLUMN command TEXT;
ALTER TABLE calc_runs ADD COLUMN request_json TEXT;
ALTER TABLE calc_runs ADD COLUMN project_revision INTEGER;
ALTER TABLE calc_runs ADD COLUMN rules_json TEXT;

-- Registro de aprobación humana: no sustituye la firma legal del responsable.
CREATE TABLE approvals (
    id               TEXT PRIMARY KEY,
    project_id       TEXT NOT NULL REFERENCES projects (id),
    project_revision INTEGER NOT NULL,
    reviewer_name    TEXT NOT NULL CHECK (length(reviewer_name) BETWEEN 1 AND 200),
    reviewer_role    TEXT NOT NULL CHECK (length(reviewer_role) BETWEEN 1 AND 200),
    scope            TEXT NOT NULL CHECK (length(scope) BETWEEN 1 AND 4000),
    statement        TEXT,
    runs_json        TEXT NOT NULL,
    approved_at      TEXT NOT NULL
);
CREATE INDEX idx_approvals_project ON approvals (project_id);
CREATE TRIGGER approvals_no_update BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
CREATE TRIGGER approvals_no_delete BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;

-- Informes generados: archivos en workspace/reports con su SHA-256 y el manifiesto de lo que contienen.
CREATE TABLE reports (
    id               TEXT PRIMARY KEY,
    project_id       TEXT NOT NULL REFERENCES projects (id),
    project_revision INTEGER NOT NULL,
    stamp            TEXT NOT NULL CHECK (stamp IN ('preliminary_not_validated', 'reviewer_approved')),
    manifest_json    TEXT NOT NULL,
    pdf_relpath      TEXT NOT NULL,
    pdf_sha256       TEXT NOT NULL CHECK (length(pdf_sha256) = 64),
    csv_relpath      TEXT NOT NULL,
    csv_sha256       TEXT NOT NULL CHECK (length(csv_sha256) = 64),
    created_at       TEXT NOT NULL
);
CREATE INDEX idx_reports_project ON reports (project_id);
CREATE TRIGGER reports_no_update BEFORE UPDATE ON reports
BEGIN SELECT RAISE(ABORT, 'reports is append-only'); END;
CREATE TRIGGER reports_no_delete BEFORE DELETE ON reports
BEGIN SELECT RAISE(ABORT, 'reports is append-only'); END;

-- Un resultado guardado no se modifica ni se borra: una revisión histórica conserva sus resultados.
CREATE TRIGGER calc_runs_no_update BEFORE UPDATE ON calc_runs
BEGIN SELECT RAISE(ABORT, 'calc_runs is append-only'); END;
CREATE TRIGGER calc_runs_no_delete BEFORE DELETE ON calc_runs
BEGIN SELECT RAISE(ABORT, 'calc_runs is append-only'); END;
