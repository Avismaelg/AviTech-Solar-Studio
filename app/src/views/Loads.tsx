import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, Load, pickFile, ProfileSummary, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { formatValue, label } from "../labels";

const empty = { name: "", power_w: "", quantity: "1", hours_per_day: "", utilization_factor: "", simultaneity_factor: "",
                phase: "", criticality: "", provenance: "documentary", notes: "" };

function AddLoad({ projectId, onAdded }: { projectId: string; onAdded: () => void }) {
  const [f, setF] = useState(empty);
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      await call("load.add", compact({
        project_id: projectId, name: f.name.trim(),
        power_w: requiredNumber(f.power_w, "Potencia"),
        quantity: requiredNumber(f.quantity, "Cantidad"),
        hours_per_day: requiredNumber(f.hours_per_day, "Horas al día"),
        utilization_factor: numberOrNull(f.utilization_factor, "Factor de utilización"),
        simultaneity_factor: numberOrNull(f.simultaneity_factor, "Factor de simultaneidad"),
        phase: textOrNull(f.phase), criticality: textOrNull(f.criticality),
        provenance: f.provenance, notes: textOrNull(f.notes),
      }));
      setF(empty);
      onAdded();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Agregar carga</h3>
      <label>Nombre<input required value={f.name} onChange={set("name")} /></label>
      <label>Potencia (W)<input required inputMode="decimal" value={f.power_w} onChange={set("power_w")} /></label>
      <label>Cantidad<input required inputMode="numeric" value={f.quantity} onChange={set("quantity")} /></label>
      <label>Horas al día<input required inputMode="decimal" value={f.hours_per_day} onChange={set("hours_per_day")} /></label>
      <label>Factor de utilización (0–1)<input inputMode="decimal" placeholder="sin dato" value={f.utilization_factor} onChange={set("utilization_factor")} /></label>
      <label>Factor de simultaneidad (0–1)<input inputMode="decimal" placeholder="sin dato" value={f.simultaneity_factor} onChange={set("simultaneity_factor")} /></label>
      <label>Fase
        <select value={f.phase} onChange={set("phase")}>
          <option value="">Sin dato</option>
          {["L1", "L2", "L3", "L1-L2", "L2-L3", "L1-L3", "three_phase"].map((p) => <option key={p} value={p}>{p === "three_phase" ? "Trifásica" : p}</option>)}
        </select>
      </label>
      <label>Criticidad
        <select value={f.criticality} onChange={set("criticality")}>
          <option value="">Sin dato</option>
          {["critical", "essential", "non_critical"].map((c) => <option key={c} value={c}>{label(c)}</option>)}
        </select>
      </label>
      <label>Procedencia
        <select value={f.provenance} onChange={set("provenance")}>
          {["measured", "documentary", "estimated"].map((p) => <option key={p} value={p}>{label(p)}</option>)}
        </select>
      </label>
      <label className="wide">Notas<input value={f.notes} onChange={set("notes")} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Agregar carga</button></div>
    </form>
  );
}

const windowsText = (w: Load["operating_windows"]) => (w ? w.map((x) => `${x.from}-${x.to}`).join("; ") : "");

function ScheduleEditor({ load, onSaved }: { load: Load; onSaved: () => void }) {
  const [text, setText] = useState(windowsText(load.operating_windows));
  const [error, setError] = useState<EngineError>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    const parts = text.split(";").map((s) => s.trim()).filter(Boolean);
    const windows = parts.map((p) => {
      const [from, to] = p.split("-").map((s) => s.trim());
      return { from, to };
    });
    if (windows.some((w) => !w.from || !w.to)) {
      setError(new EngineError("invalid_schedule", "Use el formato HH:MM-HH:MM separado por «;».", {}, []));
      return;
    }
    try {
      await call("load.set_schedule", { load_id: load.load_id, windows });
      onSaved();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="record-form" onSubmit={submit}>
      <label className="wide">Ventanas de uso (deben sumar {formatValue(load.hours_per_day, "h")})
        <input value={text} placeholder="18:00-21:00; 06:30-07:00" onChange={(e) => setText(e.target.value)} />
      </label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Guardar horario</button></div>
    </form>
  );
}

export function Loads({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ loads: Load[] }>("load.list", { project_id: projectId }, [projectId]);
  const [editing, setEditing] = useState<string>();
  const [calc, setCalc] = useState<CalcResult>();
  const [calcError, setCalcError] = useState<EngineError>();

  async function run(command: string) {
    setCalcError(undefined);
    try {
      setCalc((await call<CalcResult>(command, { project_id: projectId })).data);
    } catch (err) {
      setCalc(undefined);
      setCalcError(asEngineError(err));
    }
  }

  return (
    <div>
      <ErrorBox error={error} />
      {result && (
        result.data.loads.length === 0 ? <p className="muted">Sin cargas registradas.</p> : (
          <table className="list">
            <thead><tr><th>Carga</th><th>Potencia</th><th>Cant.</th><th>h/día</th><th>fu</th><th>Criticidad</th><th>Procedencia</th><th>Ventanas de uso</th><th /></tr></thead>
            <tbody>
              {result.data.loads.map((l) => (
                <LoadRow key={l.load_id} l={l} editing={editing === l.load_id} readOnly={readOnly}
                         onToggle={() => setEditing(editing === l.load_id ? undefined : l.load_id)}
                         onSaved={() => { setEditing(undefined); reload(); }} />
              ))}
            </tbody>
          </table>
        )
      )}
      <div className="actions">
        <button onClick={() => run("calc.load_energy")}>Calcular energía diaria</button>
        <button onClick={() => run("calc.estimated_profile")}>Calcular perfil estimado (día tipo)</button>
      </div>
      <ErrorBox error={calcError} />
      {calc && <CalcResultView result={calc} />}
      {!readOnly && <AddLoad projectId={projectId} onAdded={() => { setCalc(undefined); reload(); }} />}
      <MeasuredProfiles projectId={projectId} readOnly={readOnly} />
    </div>
  );
}

function LoadRow({ l, editing, readOnly, onToggle, onSaved }:
  { l: Load; editing: boolean; readOnly: boolean; onToggle: () => void; onSaved: () => void }) {
  return (
    <>
      <tr>
        <td>{l.name}</td>
        <td>{formatValue(l.power_w, "W")}</td>
        <td>{l.quantity}</td>
        <td>{formatValue(l.hours_per_day)}</td>
        <td>{l.utilization_factor ?? <span className="muted">sin dato</span>}</td>
        <td>{label(l.criticality)}</td>
        <td>{label(l.provenance)}</td>
        <td>{windowsText(l.operating_windows) || <span className="muted">sin horario</span>}</td>
        <td>{!readOnly && <button className="secondary" onClick={onToggle}>{editing ? "Cerrar" : "Horario"}</button>}</td>
      </tr>
      {editing && <tr><td colSpan={9}><ScheduleEditor load={l} onSaved={onSaved} /></td></tr>}
    </>
  );
}

function MeasuredProfiles({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ profiles: ProfileSummary[] }>("profile.list", { project_id: projectId }, [projectId]);
  const [f, setF] = useState({ name: "", timezone: "America/Santo_Domingo", resolution: "60", quantity: "power", unit: "kW",
                               convention: "interval_start", provenance: "measured" });
  const [importError, setImportError] = useState<EngineError>();
  const [warnings, setWarnings] = useState<string[]>([]);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function importCsv() {
    setImportError(undefined);
    setWarnings([]);
    try {
      const path = await pickFile("CSV de perfil (timestamp,value)", ["csv"]);
      if (path === null) return;
      const res = await call<ProfileSummary>("profile.import_csv", compact({
        project_id: projectId, source_path: path, name: textOrNull(f.name), timezone: f.timezone.trim(),
        resolution_minutes: Number(f.resolution), quantity: f.quantity, unit: f.unit.trim(),
        timestamp_convention: f.convention, provenance: f.provenance,
      }));
      setWarnings(res.warnings.map((w) => w.message));
      reload();
    } catch (err) {
      setImportError(asEngineError(err));
    }
  }

  return (
    <section className="card">
      <h3>Perfiles medidos</h3>
      {!readOnly && (
        <div className="form-grid">
          <label>Nombre<input value={f.name} placeholder="nombre del archivo" onChange={set("name")} /></label>
          <label>Zona horaria (IANA)<input value={f.timezone} onChange={set("timezone")} /></label>
          <label>Resolución
            <select value={f.resolution} onChange={set("resolution")}>
              {["5", "10", "15", "30", "60"].map((r) => <option key={r} value={r}>{r} min</option>)}
            </select>
          </label>
          <label>Magnitud
            <select value={f.quantity} onChange={(e) => setF({ ...f, quantity: e.target.value, unit: e.target.value === "power" ? "kW" : "kWh" })}>
              <option value="power">Potencia media del intervalo</option>
              <option value="energy">Energía del intervalo</option>
            </select>
          </label>
          <label>Unidad<input value={f.unit} onChange={set("unit")} /></label>
          <label>La marca de tiempo indica
            <select value={f.convention} onChange={set("convention")}>
              <option value="interval_start">Inicio del intervalo</option>
              <option value="interval_end">Fin del intervalo</option>
            </select>
          </label>
          <label>Procedencia
            <select value={f.provenance} onChange={set("provenance")}>
              <option value="measured">{label("measured")}</option>
              <option value="documentary">{label("documentary")}</option>
            </select>
          </label>
          <div className="actions">
            <button onClick={importCsv}>Elegir CSV e importar</button>
            <span className="muted">Encabezado exacto «timestamp,value»; marcas ISO 8601; punto decimal. Los huecos no se rellenan.</span>
          </div>
        </div>
      )}
      <ErrorBox error={importError} />
      {warnings.length > 0 && <div className="msg msg-warning"><ul>{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></div>}
      <ErrorBox error={error} />
      {result && (result.data.profiles.length === 0 ? <p className="muted">Sin perfiles medidos.</p> : (
        <table className="list">
          <thead><tr><th>Perfil</th><th>Período (UTC)</th><th>Resolución</th><th>Intervalos</th><th>Días cubiertos</th><th>Energía</th><th>Promedio diario</th><th>Pico (media del intervalo)</th><th>Huecos</th></tr></thead>
          <tbody>
            {result.data.profiles.map((p) => (
              <tr key={p.profile_id}>
                <td>{p.name}<div className="muted">{p.source_filename} · {p.timezone}</div></td>
                <td>{p.first_interval_start_utc} → {p.last_interval_end_utc}</td>
                <td>{p.resolution_minutes} min</td>
                <td>{p.interval_count}</td>
                <td>{formatValue(p.covered_days)}</td>
                <td>{formatValue(p.total_energy_kwh, "kWh")}</td>
                <td>{formatValue(p.average_daily_energy_kwh, "kWh/d")}</td>
                <td>{formatValue(p.peak_interval_average_power_kw, "kW")}</td>
                <td>{p.gaps.length === 0 ? "Ninguno" : `${p.gaps.length} (${p.gaps.reduce((s, g) => s + g.missing_intervals, 0)} intervalos)`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </section>
  );
}
