import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber } from "../components/form";

function PvSizing({ projectId }: { projectId: string }) {
  const [f, setF] = useState({ energy: "", hsp: "", pr: "", module: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function fromLoads() {
    setError(undefined);
    try {
      const { data } = await call<CalcResult>("calc.load_energy", { project_id: projectId });
      const energy = data.outputs.find((o) => o.name === "daily_energy");
      if (data.status === "not_computable" || !energy) {
        setError(new EngineError("not_computable", data.errors.map((e) => e.message).join(" ") || "Sin energía diaria.", {}, []));
        return;
      }
      setF({ ...f, energy: String(energy.value) });
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.pv_sizing", {
        project_id: projectId, target_daily_energy_kwh: requiredNumber(f.energy, "Energía objetivo"),
        hsp: requiredNumber(f.hsp, "HSP"), performance_ratio: requiredNumber(f.pr, "PR"),
        module_power_w: requiredNumber(f.module, "Potencia del módulo"),
      })).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Potencia FV inicial (RF-10)</h3>
      <label>Energía objetivo (kWh/día)<input required inputMode="decimal" value={f.energy} onChange={set("energy")} /></label>
      <label>HSP (kWh/m²·día)<input required inputMode="decimal" value={f.hsp} onChange={set("hsp")} /></label>
      <label>PR (0–1)<input required inputMode="decimal" value={f.pr} onChange={set("pr")} /></label>
      <label>Potencia del módulo (W, STC)<input required inputMode="decimal" value={f.module} onChange={set("module")} /></label>
      <p className="muted">HSP y PR son supuestos: anote su fuente. El resultado es una estimación, no una simulación horaria.</p>
      <ErrorBox error={error} />
      <div className="actions">
        <button type="submit">Calcular potencia FV</button>
        <button type="button" className="secondary" onClick={fromLoads}>Tomar energía del inventario de cargas</button>
      </div>
      {result && <CalcResultView result={result} />}
    </form>
  );
}

function BatterySizing({ projectId }: { projectId: string }) {
  const [f, setF] = useState({ power: "", autonomy: "", dod: "", eff: "", reserve: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.battery_sizing", compact({
        project_id: projectId, critical_power_w: numberOrNull(f.power, "Potencia crítica"),
        autonomy_h: requiredNumber(f.autonomy, "Autonomía"), depth_of_discharge: requiredNumber(f.dod, "DoD"),
        efficiency: requiredNumber(f.eff, "Eficiencia"), reserve_fraction: numberOrNull(f.reserve, "Reserva"),
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Energía de baterías (RF-15)</h3>
      <label>Potencia crítica (W)<input inputMode="decimal" placeholder="desde cargas críticas" value={f.power} onChange={set("power")} /></label>
      <label>Autonomía (h)<input required inputMode="decimal" value={f.autonomy} onChange={set("autonomy")} /></label>
      <label>Profundidad de descarga (0–1)<input required inputMode="decimal" value={f.dod} onChange={set("dod")} /></label>
      <label>Eficiencia (0–1)<input required inputMode="decimal" value={f.eff} onChange={set("eff")} /></label>
      <label>Reserva (fracción, opcional)<input inputMode="decimal" value={f.reserve} onChange={set("reserve")} /></label>
      <p className="muted">Si deja vacía la potencia crítica, se suman las cargas marcadas como «Crítica» en el inventario.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Calcular energía de baterías</button></div>
      {result && <CalcResultView result={result} />}
    </form>
  );
}

export function Sizing({ projectId }: { projectId: string }) {
  return (
    <div>
      <PvSizing projectId={projectId} />
      <BatterySizing projectId={projectId} />
    </div>
  );
}
