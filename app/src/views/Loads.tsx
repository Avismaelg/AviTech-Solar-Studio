import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, Load, useQuery } from "../api";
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
