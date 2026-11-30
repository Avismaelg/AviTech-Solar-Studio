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


type DeviceCheck = { test: string; label: string; result: "pass" | "fail" | "review"; detail: string };
const RESULT: Record<DeviceCheck["result"], [string, string]> = {
  pass: ["Cumple", "status-recorded"], fail: ["No cumple", "status-missing"], review: ["Requiere revisión", "status-unknown"],
};

function DeviceChecks({ result }: { result?: CalcResult }) {
  const checks = (result?.details as { checks?: DeviceCheck[] } | undefined)?.checks;
  if (!checks) return null;
  return (
    <table className="list checks">
      <thead><tr><th>Comprobación</th><th>Datos</th><th>Resultado</th></tr></thead>
      <tbody>
        {checks.map((c) => (
          <tr key={c.test}>
            <td>{c.label}</td>
            <td>{c.detail}</td>
            <td><span className={`status ${RESULT[c.result][1]}`}>{RESULT[c.result][0]}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function InverterCheck({ projectId }: { projectId: string }) {
  const [inverter, setInverter] = useState("");
  const [dc, setDc] = useState("");
  const [exportRequired, setExportRequired] = useState(false);
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.inverter_check", compact({
        project_id: projectId, inverter_id: inverter, dc_power_kwp: numberOrNull(dc, "Potencia DC"), export_required: exportRequired,
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Inversor frente a la acometida y la topología (RF-12)</h3>
      <EquipmentSelect category="inverter" label="Inversor" value={inverter} onChange={setInverter} />
      <label>Potencia DC instalada (kWp, opcional)<input inputMode="decimal" value={dc} onChange={(e) => setDc(e.target.value)} /></label>
      <label className="inline"><input type="checkbox" checked={exportRequired} onChange={(e) => setExportRequired(e.target.checked)} /> Se requiere exportar a la red</label>
      <p className="muted">Usa la topología del proyecto y el tipo, la tensión y la frecuencia de la acometida registrados en el levantamiento.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Comprobar inversor</button></div>
      <DeviceChecks result={result} />
      {result && <CalcResultView result={result} />}
    </form>
  );
}

function ProtectionCheck({ projectId }: { projectId: string }) {
  const [device, setDevice] = useState("");
  const [f, setF] = useState({ type: "dc", voltage: "", current: "", fault: "", source: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.protection_check", compact({
        project_id: projectId, protection_id: device, current_type: f.type,
        max_voltage_v: requiredNumber(f.voltage, "Tensión máxima del circuito"),
        operating_current_a: requiredNumber(f.current, "Corriente de operación"),
        available_fault_current_ka: numberOrNull(f.fault, "Corriente de falla"), fault_current_source: textOrNull(f.source),
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Protección frente al circuito (RF-14)</h3>
      <EquipmentSelect category="protection" label="Dispositivo" value={device} onChange={setDevice} />
      <label>Tipo de circuito
        <select value={f.type} onChange={set("type")}><option value="dc">DC</option><option value="ac">AC</option></select>
      </label>
      <label>Tensión máxima del circuito (V)<input required inputMode="decimal" value={f.voltage} placeholder="DC: Voc máxima del string" onChange={set("voltage")} /></label>
      <label>Corriente de operación (A)<input required inputMode="decimal" value={f.current} onChange={set("current")} /></label>
      <label>Corriente de falla disponible (kA)<input inputMode="decimal" value={f.fault} onChange={set("fault")} /></label>
      <label className="wide">Fuente de la corriente de falla<input value={f.source} placeholder="distribuidora, estudio, cálculo…" onChange={set("source")} /></label>
      <p className="muted">Sin corriente de falla ni su fuente no se valida. No sustituye la revisión de interconexión.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Comprobar protección</button></div>
      <DeviceChecks result={result} />
      {result && <CalcResultView result={result} />}
    </form>
  );
}

export function Electrical({ projectId }: { projectId: string }) {
  return (
    <div>
      <InverterCheck projectId={projectId} />
      <StringCheck projectId={projectId} />
      <VoltageDrop projectId={projectId} />
      <ProtectionCheck projectId={projectId} />
    </div>
  );
}
