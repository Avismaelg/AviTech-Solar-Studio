import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { EquipmentSelect } from "../components/EquipmentSelect";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";

function VoltageDrop({ projectId }: { projectId: string }) {
  const [f, setF] = useState({ name: "", topology: "dc", length: "", current: "", material: "copper", section: "",
                               rho: "", rhoSource: "", voltage: "", method: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.voltage_drop", compact({
        project_id: projectId, circuit_name: textOrNull(f.name), topology: f.topology,
        length_one_way_m: requiredNumber(f.length, "Longitud"), current_a: requiredNumber(f.current, "Corriente"),
        material: f.material, cross_section_mm2: requiredNumber(f.section, "Sección"),
        resistivity_ohm_mm2_per_m: requiredNumber(f.rho, "Resistividad"), resistivity_source: f.rhoSource.trim(),
        nominal_voltage_v: numberOrNull(f.voltage, "Tensión nominal"), installation_method: textOrNull(f.method),
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Caída de tensión (RF-13)</h3>
      <label>Circuito<input value={f.name} placeholder="p. ej. string 1 → inversor" onChange={set("name")} /></label>
      <label>Tipo
        <select value={f.topology} onChange={set("topology")}>
          <option value="dc">DC (ida y vuelta)</option>
          <option value="ac_single_phase">AC monofásico (resistivo)</option>
          <option value="ac_three_phase">AC trifásico (método pendiente)</option>
        </select>
      </label>
      <label>Longitud de un sentido (m)<input required inputMode="decimal" value={f.length} onChange={set("length")} /></label>
      <label>Corriente (A)<input required inputMode="decimal" value={f.current} onChange={set("current")} /></label>
      <label>Material
        <select value={f.material} onChange={set("material")}><option value="copper">Cobre</option><option value="aluminium">Aluminio</option></select>
      </label>
      <label>Sección (mm²)<input required inputMode="decimal" value={f.section} onChange={set("section")} /></label>
      <label>Resistividad (Ω·mm²/m)<input required inputMode="decimal" value={f.rho} onChange={set("rho")} /></label>
      <label className="wide">Fuente de la resistividad (y su temperatura de referencia)<input required value={f.rhoSource} onChange={set("rhoSource")} /></label>
      <label>Tensión nominal (V)<input inputMode="decimal" placeholder="para el %" value={f.voltage} onChange={set("voltage")} /></label>
      <label>Método de instalación<input value={f.method} onChange={set("method")} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Calcular caída de tensión</button></div>
      {result && <CalcResultView result={result} />}
    </form>
  );
}

type Check = { test: string; label: string; equation: string; value: number; operator: string; limit: number; unit: string; pass: boolean };

function StringCheck({ projectId }: { projectId: string }) {
  const [module, setModule] = useState("");
  const [inverter, setInverter] = useState("");
  const [f, setF] = useState({ tmin: "", tmax: "", source: "", series: "", parallel: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.string_check", compact({
        project_id: projectId, module_id: module, inverter_id: inverter,
        t_min_c: numberOrNull(f.tmin, "Temperatura mínima"), t_max_cell_c: numberOrNull(f.tmax, "Temperatura máxima de célula"),
        temperature_source: textOrNull(f.source),
        modules_in_series: numberOrNull(f.series, "Módulos en serie"), strings_per_mppt: numberOrNull(f.parallel, "Strings por MPPT"),
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  const details = result?.details as { valid_series?: number[]; valid_parallel_per_mppt?: number[]; checks?: Check[] } | undefined;
  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Strings (RF-11)</h3>
      <EquipmentSelect category="pv_module" label="Módulo" value={module} onChange={setModule} />
      <EquipmentSelect category="inverter" label="Inversor" value={inverter} onChange={setInverter} />
      <label>Temperatura mínima ambiente de diseño (°C)<input inputMode="decimal" value={f.tmin} onChange={set("tmin")} /></label>
      <label>Temperatura máxima de célula (°C)<input inputMode="decimal" value={f.tmax} onChange={set("tmax")} /></label>
      <label className="wide">Fuente de las temperaturas<input value={f.source} placeholder="estación, registro histórico, norma…" onChange={set("source")} /></label>
      <label>Módulos en serie (opcional)<input inputMode="numeric" value={f.series} onChange={set("series")} /></label>
      <label>Strings por MPPT (opcional)<input inputMode="numeric" value={f.parallel} onChange={set("parallel")} /></label>
      <p className="muted">Sin temperaturas de diseño ni su fuente no se valida ninguna configuración. No se aplican márgenes normativos.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Verificar strings</button></div>
      {details?.valid_series && details.valid_series.length > 0 && (
        <p className="msg msg-ok">Longitudes válidas: {details.valid_series[0]} a {details.valid_series[details.valid_series.length - 1]} módulos en serie;
          hasta {details.valid_parallel_per_mppt?.slice(-1)[0] ?? "—"} strings por MPPT.</p>
      )}
      {details?.checks && (
        <table className="list checks">
          <thead><tr><th>Prueba</th><th>Ecuación y datos</th><th>Límite</th><th>Resultado</th></tr></thead>
          <tbody>
            {details.checks.map((c) => (
              <tr key={c.test}>
                <td>{c.label}</td>
                <td><code>{c.equation}</code></td>
                <td>{c.operator === "<=" ? "≤" : "≥"} {c.limit} {c.unit}</td>
                <td><span className={c.pass ? "status status-recorded" : "status status-missing"}>{c.pass ? "Cumple" : "No cumple"}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {result && <CalcResultView result={result} />}
    </form>
  );
}

export function Electrical({ projectId }: { projectId: string }) {
  return (
    <div>
      <StringCheck projectId={projectId} />
      <VoltageDrop projectId={projectId} />
    </div>
  );
}
