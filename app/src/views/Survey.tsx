import { FormEvent, ReactNode, useState } from "react";
import { asEngineError, call, EngineError, MeasurementHistory, Msg, Provenance, SurveyField, SurveyRequirements, useQuery } from "../api";
import { ErrorBox, Warnings } from "../components/Messages";
import { compact, requiredNumber, textOrNull } from "../components/form";
import { formatValue, label } from "../labels";
import { EvidenceSelect } from "./EvidenceView";

const PROVENANCES: Provenance[] = ["measured", "documentary", "estimated", "unknown"];

function RecordForm({ projectId, field, onDone }: { projectId: string; field: SurveyField; onDone: (w: Msg[]) => void }) {
  const [prov, setProv] = useState<Provenance>("measured");
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState(field.unit_hint ?? "");
  const [measuredAt, setMeasuredAt] = useState("");
  const [method, setMethod] = useState("");
  const [instrument, setInstrument] = useState("");
  const [operator, setOperator] = useState("");
  const [reason, setReason] = useState("");
  const [evidenceId, setEvidenceId] = useState("");
  const [error, setError] = useState<EngineError>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const valuePart =
        prov === "unknown" ? { unknown_reason: textOrNull(reason) }
        : field.kind === "quantity" ? { value: requiredNumber(value, field.label), unit: textOrNull(unit) }
        : { value_text: textOrNull(value) };
      const { warnings } = await call("measurement.record", compact({
        project_id: projectId, parameter: field.key, provenance: prov, ...valuePart,
        measured_at: textOrNull(measuredAt), method: textOrNull(method),
        instrument: textOrNull(instrument), operator: textOrNull(operator), evidence_id: textOrNull(evidenceId),
      }));
      onDone(warnings);
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  const options = field.options;
  return (
    <form className="record-form" onSubmit={submit}>
      <label>Procedencia
        <select value={prov} onChange={(e) => setProv(e.target.value as Provenance)}>
          {PROVENANCES.map((p) => <option key={p} value={p}>{label(p)}</option>)}
        </select>
      </label>
      {prov === "unknown" ? (
        <label className="wide">Motivo por el que se desconoce<input required value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      ) : options ? (
        <label>Valor
          <select required value={value} onChange={(e) => setValue(e.target.value)}>
            <option value="">Seleccione…</option>
            {options.map((o) => <option key={o} value={o}>{label(o)}</option>)}
          </select>
        </label>
      ) : field.kind === "quantity" ? (
        <>
          <label>Valor<input required inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} /></label>
          <label>Unidad<input required value={unit} onChange={(e) => setUnit(e.target.value)} /></label>
        </>
      ) : (
        <label className="wide">Valor<input required value={value} onChange={(e) => setValue(e.target.value)} /></label>
      )}
      {prov === "measured" && (
        <>
          <label>Fecha y hora<input type="datetime-local" required value={measuredAt} onChange={(e) => setMeasuredAt(e.target.value)} /></label>
          <label>Método<input required value={method} onChange={(e) => setMethod(e.target.value)} /></label>
          <label>Instrumento<input value={instrument} onChange={(e) => setInstrument(e.target.value)} /></label>
          <label>Operador<input value={operator} onChange={(e) => setOperator(e.target.value)} /></label>
        </>
      )}
      {prov !== "unknown" && <EvidenceSelect projectId={projectId} value={evidenceId} onChange={setEvidenceId} />}
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Guardar dato</button></div>
    </form>
  );
}

function requiredText(f: SurveyField): string {
  if (f.required === true) return "Obligatorio";
  if (f.required === false) return "No obligatorio";
  return `Depende de: ${f.depends_on.join(", ")}`;
}

const VIRTUAL_HINT: Record<string, string> = {
  "project.location": "Se edita en «Datos del proyecto».",
  "project.topology": "Se edita en «Datos del proyecto».",
  "loads.critical": "Marque al menos una carga como «Crítica» en «Cargas».",
};

export function Survey({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<SurveyRequirements>("survey.requirements", { project_id: projectId }, [projectId]);
  const [open, setOpen] = useState<string>();
  const [historyOf, setHistoryOf] = useState<string>();
  const [lastWarnings, setLastWarnings] = useState<Msg[]>([]);

  if (error) return <ErrorBox error={error} />;
  if (!result) return <p className="muted">Cargando…</p>;
  const req = result.data;
  const sections = [...new Set(req.fields.map((f) => f.section))];

  return (
    <div>
      <div className={`msg ${req.complete ? "msg-ok" : "msg-warning"}`}>
        {req.complete ? "Levantamiento completo según el catálogo." : "Levantamiento incompleto."}
        {req.missing_required.length > 0 && <> Faltan {req.missing_required.length} datos obligatorios.</>}
        {req.indeterminate.length > 0 && <> {req.indeterminate.length} campos dependen de respuestas pendientes.</>}
        {req.unknown_required.length > 0 && <> {req.unknown_required.length} obligatorios registrados como desconocidos.</>}
        <span className="muted"> Catálogo {req.catalog.id} v{req.catalog.version} ({req.catalog.status === "draft" ? "borrador sin revisión" : req.catalog.status}).</span>
      </div>
      <Warnings items={result.warnings} />
      <Warnings items={lastWarnings} title="Avisos del último dato guardado" />
      {sections.map((s) => (
        <section key={s} className="card">
          <h3>{label(s)}</h3>
          <table className="survey">
            <tbody>
              {req.fields.filter((f) => f.section === s).map((f) => (
                <FieldRow key={f.key} f={f} isOpen={open === f.key} readOnly={readOnly}
                          onToggle={() => setOpen(open === f.key ? undefined : f.key)}
                          historyOpen={historyOf === f.key}
                          onHistory={() => setHistoryOf(historyOf === f.key ? undefined : f.key)}
                          history={<History field={f} readOnly={readOnly}
                                            onCorrected={(w) => { setLastWarnings(w); reload(); }} />}>
                  <RecordForm projectId={projectId} field={f}
                              onDone={(w) => { setLastWarnings(w); setOpen(undefined); reload(); }} />
                </FieldRow>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}

function FieldRow({ f, isOpen, readOnly, onToggle, children, historyOpen, onHistory, history }:
  { f: SurveyField; isOpen: boolean; readOnly: boolean; onToggle: () => void; children: ReactNode;
    historyOpen: boolean; onHistory: () => void; history: ReactNode }) {
  const status = f.status === "unknown" ? `Desconocido: ${(f.unknown_reasons ?? []).filter(Boolean).join("; ")}` : label(f.status);
  const missing = f.required === true && f.status === "missing";
  return (
    <>
      <tr className={missing ? "row-missing" : undefined}>
        <th>{f.label}<div className="muted">{f.key}</div></th>
        <td>{requiredText(f)}</td>
        <td><span className={`status status-${f.status}`}>{status}</span></td>
        <td>{f.status === "recorded" ? formatValue(f.value, f.unit) : "—"}</td>
        <td>
          {f.kind === "virtual" ? <span className="muted">{VIRTUAL_HINT[f.key]}</span> : (
            <div className="actions">
              {!readOnly && <button className="secondary" onClick={onToggle}>{isOpen ? "Cerrar" : "Registrar"}</button>}
              {f.measurement_ids.length > 0 && (
                <button className="secondary" onClick={onHistory}>
                  {historyOpen ? "Ocultar historial" : `Historial (${f.measurement_ids.length})`}
                </button>
              )}
            </div>
          )}
        </td>
      </tr>
      {isOpen && <tr><td colSpan={5}>{children}</td></tr>}
      {historyOpen && <tr><td colSpan={5}>{history}</td></tr>}
    </>
  );
}

function versionValue(v: MeasurementHistory["versions"][number]): string {
  if (v.provenance === "unknown") return `Desconocido (${v.unknown_reason ?? "sin motivo"})`;
  return v.value !== null ? formatValue(v.value, v.unit) : formatValue(v.value_text);
}

/** Every reading of a field with its full, immutable version history (RF-03). */
function History({ field, readOnly, onCorrected }: { field: SurveyField; readOnly: boolean; onCorrected: (w: Msg[]) => void }) {
  return (
    <div className="history">
      {field.measurement_ids.map((id) => (
        <ReadingHistory key={id} id={id} field={field} readOnly={readOnly} onCorrected={onCorrected} />
      ))}
    </div>
  );
}

function ReadingHistory({ id, field, readOnly, onCorrected }:
  { id: string; field: SurveyField; readOnly: boolean; onCorrected: (w: Msg[]) => void }) {
  const { result, error, reload } = useQuery<MeasurementHistory>("measurement.history", { measurement_id: id }, [id]);
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [correctError, setCorrectError] = useState<EngineError>();
  const [correcting, setCorrecting] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (!result) return <p className="muted">Cargando…</p>;
  const versions = result.data.versions;
  const current = versions[versions.length - 1];

  async function submit(e: FormEvent) {
    e.preventDefault();
    setCorrectError(undefined);
    try {
      const patch = field.kind === "quantity" ? { value: requiredNumber(value, field.label) } : { value_text: textOrNull(value) };
      const { warnings } = await call("measurement.correct", { measurement_id: id, change_reason: reason.trim(), ...patch });
      setCorrecting(false);
      setValue("");
      setReason("");
      reload();
      onCorrected(warnings);
    } catch (err) {
      setCorrectError(asEngineError(err));
    }
  }

  return (
    <div className="card">
      <table className="list">
        <thead>
          <tr><th>Versión</th><th>Valor</th><th>Procedencia</th><th>Fecha de medición</th><th>Método / instrumento</th><th>Motivo del cambio</th><th>Registrada</th></tr>
        </thead>
        <tbody>
          {versions.map((v) => (
            <tr key={v.version}>
              <td>v{v.version} {v === current && <span className="badge">vigente</span>}</td>
              <td>{versionValue(v)}</td>
              <td>{label(v.provenance)}</td>
              <td>{v.measured_at ?? "—"}</td>
              <td>{[v.method, v.instrument].filter(Boolean).join(" · ") || "—"}</td>
              <td>{v.change_reason ?? "—"}</td>
              <td>{new Date(v.recorded_at).toLocaleString("es-DO")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!readOnly && current.provenance !== "unknown" && (correcting ? (
        <form className="record-form" onSubmit={submit}>
          <label>Valor corregido{field.kind === "quantity" && current.unit ? ` (${current.unit})` : ""}
            {field.options ? (
              <select required value={value} onChange={(e) => setValue(e.target.value)}>
                <option value="">Seleccione…</option>
                {field.options.map((o) => <option key={o} value={o}>{label(o)}</option>)}
              </select>
            ) : <input required value={value} onChange={(e) => setValue(e.target.value)} />}
          </label>
          <label className="wide">Motivo de la corrección<input required value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          <ErrorBox error={correctError} />
          <div className="actions">
            <button type="submit">Guardar corrección</button>
            <button type="button" className="secondary" onClick={() => setCorrecting(false)}>Cancelar</button>
          </div>
        </form>
      ) : (
        <div className="actions">
          <button className="secondary" onClick={() => setCorrecting(true)}>Corregir valor</button>
          <span className="muted">La versión anterior se conserva.</span>
        </div>
      ))}
    </div>
  );
}
