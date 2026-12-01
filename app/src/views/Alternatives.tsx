import { FormEvent, Fragment, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { EquipmentSelect } from "../components/EquipmentSelect";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { formatValue } from "../labels";

type Price = { unit_cost: number; source: string };
type Accessory = { description: string; quantity: number; unit: string; status: "explicit" | "pending"; unit_cost?: number | null; cost_source?: string | null };
type Config = {
  currency: string; module_id: string; module_count: number; inverter_id: string; inverter_count: number;
  battery_id?: string | null; battery_count?: number | null; prices?: Record<string, Price>; accessories?: Accessory[]; notes?: string | null;
};
type Alternative = { alternative_id: string; name: string; config: Config; recommended: boolean; updated_at: string };
type BomLine = { item: string; description: string; quantity: number; unit: string; status: string; unit_cost?: number; subtotal?: number; cost_source?: string };
type Evaluation = {
  alternative_id: string; name: string; recommended: boolean; currency: string;
  feasibility: "feasible" | "unverified" | "infeasible";
  issues: { severity: string; code: string; message: string }[];
  bom: BomLine[];
  metrics: { cost_complete: boolean; known_cost: number; dc_power_kwp?: number; ac_power_kw?: number; dc_ac_ratio?: number;
             cost_per_wp?: number; annual_ac_energy_kwh?: number; battery_energy_kwh?: number };
};

const bad = (message: string) => new EngineError("invalid_params", message, {}, []);
const FEASIBILITY: Record<Evaluation["feasibility"], [string, string]> = {
  feasible: ["Factible según comprobaciones", "status-recorded"],
  unverified: ["No verificada", "status-unknown"],
  infeasible: ["Inviable", "status-missing"],
};
const LINE_STATUS: Record<string, string> = { priced: "Con precio", price_pending: "Precio pendiente", item_pending: "Pendiente de definir" };

/** "descripción; cantidad; unidad; precio; fuente" per line, or "descripción; cantidad; unidad; pendiente". */
export function parseAccessories(text: string): Accessory[] {
  return text.split("\n").map((s) => s.trim()).filter(Boolean).map((l) => {
    const [description, qty, unit, price, source] = l.split(";").map((s) => s.trim());
    if (!description || !qty || !unit) throw bad(`Accesorio no válido: «${l}» (descripción; cantidad; unidad; precio; fuente).`);
    const quantity = requiredNumber(qty, `Cantidad de «${description}»`);
    if (price?.toLowerCase() === "pendiente") return { description, quantity, unit, status: "pending" };
    return compact({ description, quantity, unit, status: "explicit", unit_cost: price ? requiredNumber(price, `Precio de «${description}»`) : null,
                     cost_source: textOrNull(source ?? "") }) as Accessory;
  });
}

const empty = { name: "", currency: "DOP", moduleCount: "", inverterCount: "1", batteryCount: "1",
                modulePrice: "", inverterPrice: "", batteryPrice: "", priceSource: "", accessories: "", reason: "" };

function AlternativeForm({ projectId, editing, onSaved }: { projectId: string; editing?: Alternative; onSaved: () => void }) {
  const c = editing?.config;
  const [f, setF] = useState(c ? {
    ...empty, name: editing.name, currency: c.currency, moduleCount: String(c.module_count), inverterCount: String(c.inverter_count),
    batteryCount: String(c.battery_count ?? 1), modulePrice: String(c.prices?.module?.unit_cost ?? ""),
    inverterPrice: String(c.prices?.inverter?.unit_cost ?? ""), batteryPrice: String(c.prices?.battery?.unit_cost ?? ""),
    priceSource: c.prices?.module?.source ?? c.prices?.inverter?.source ?? "",
    accessories: (c.accessories ?? []).map((a) => [a.description, a.quantity, a.unit,
      a.status === "pending" ? "pendiente" : a.unit_cost ?? "", a.cost_source ?? ""].join("; ")).join("\n"),
  } : empty);
  const [module, setModule] = useState(c?.module_id ?? "");
  const [inverter, setInverter] = useState(c?.inverter_id ?? "");
  const [battery, setBattery] = useState(c?.battery_id ?? "");
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const prices: Record<string, Price> = {};
      for (const [key, value] of [["module", f.modulePrice], ["inverter", f.inverterPrice], ["battery", battery ? f.batteryPrice : ""]]) {
        const cost = numberOrNull(value, `Precio unitario (${key})`);
        if (cost === null) continue;
        if (!f.priceSource.trim()) throw bad("Indique la fuente de los precios (cotización o lista de precios).");
        prices[key] = { unit_cost: cost, source: f.priceSource.trim() };
      }
      const config = compact({
        currency: f.currency.trim(), module_id: module, module_count: requiredNumber(f.moduleCount, "Número de módulos"),
        inverter_id: inverter, inverter_count: requiredNumber(f.inverterCount, "Número de inversores"),
        battery_id: battery || null, battery_count: battery ? requiredNumber(f.batteryCount, "Número de baterías") : null,
        prices, accessories: parseAccessories(f.accessories),
      });
      if (editing) await call("alternative.update", compact({ alternative_id: editing.alternative_id, name: f.name.trim(), config, reason: textOrNull(f.reason) }));
      else await call("alternative.add", { project_id: projectId, name: f.name.trim(), config });
      if (!editing) { setF(empty); setModule(""); setInverter(""); setBattery(""); }
      onSaved();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>{editing ? `Editar «${editing.name}»` : "Nueva alternativa"}</h3>
      <label>Nombre<input required value={f.name} onChange={set("name")} /></label>
      <label>Moneda (ISO 4217)<input required value={f.currency} onChange={set("currency")} /></label>
      <EquipmentSelect category="pv_module" label="Módulo" value={module} onChange={setModule} />
      <label>Número de módulos<input required inputMode="numeric" value={f.moduleCount} onChange={set("moduleCount")} /></label>
      <EquipmentSelect category="inverter" label="Inversor" value={inverter} onChange={setInverter} />
      <label>Número de inversores<input required inputMode="numeric" value={f.inverterCount} onChange={set("inverterCount")} /></label>
      <EquipmentSelect category="battery" label="Batería (opcional)" value={battery} onChange={setBattery} optional />
      {battery && <label>Número de baterías<input inputMode="numeric" value={f.batteryCount} onChange={set("batteryCount")} /></label>}
      <label>Precio unitario del módulo<input inputMode="decimal" value={f.modulePrice} onChange={set("modulePrice")} /></label>
      <label>Precio unitario del inversor<input inputMode="decimal" value={f.inverterPrice} onChange={set("inverterPrice")} /></label>
      {battery && <label>Precio unitario de la batería<input inputMode="decimal" value={f.batteryPrice} onChange={set("batteryPrice")} /></label>}
      <label className="wide">Fuente de los precios<input value={f.priceSource} placeholder="cotización n.º …, fecha" onChange={set("priceSource")} /></label>
      <label className="wide">Accesorios: «descripción; cantidad; unidad; precio; fuente» o «…; pendiente»
        <textarea rows={3} value={f.accessories} placeholder={"Cable solar 6 mm²; 50; m; 120; cotización A\nEstructura de montaje; 1; lote; pendiente"} onChange={set("accessories")} />
      </label>
      {editing && <label className="wide">Motivo del cambio<input value={f.reason} onChange={set("reason")} /></label>}
      <p className="muted">Sin precio o con accesorios pendientes, el costo queda incompleto. Cambiar una alternativa retira su recomendación.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">{editing ? "Guardar cambios" : "Agregar alternativa"}</button></div>
    </form>
  );
}

function Comparison({ projectId, evaluations, onChanged }: { projectId: string; evaluations: Evaluation[]; onChanged: () => void }) {
  const [error, setError] = useState<EngineError>();
  const [open, setOpen] = useState<string>();

  async function recommend(id: string | null) {
    setError(undefined);
    try {
      await call("alternative.set_recommended", { project_id: projectId, alternative_id: id });
      onChanged();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <>
      <ErrorBox error={error} />
      <table className="list">
        <thead><tr><th>Alternativa</th><th>Factibilidad</th><th>P DC</th><th>P AC</th><th>Batería</th><th>Costo</th><th>Costo por Wp</th><th>Energía anual</th><th></th></tr></thead>
        <tbody>
          {evaluations.map((e) => (
            <Fragment key={e.alternative_id}>
              <tr>
                <td>{e.name}{e.recommended && <div className="stamp stamp-preliminary">Recomendada por el usuario</div>}</td>
                <td><span className={`status ${FEASIBILITY[e.feasibility][1]}`}>{FEASIBILITY[e.feasibility][0]}</span>
                  {e.issues.length > 0 && <ul className="issues">{e.issues.map((i) => <li key={i.code}>{i.message}</li>)}</ul>}</td>
                <td>{formatValue(e.metrics.dc_power_kwp, "kWp")}</td>
                <td>{formatValue(e.metrics.ac_power_kw, "kW")}</td>
                <td>{formatValue(e.metrics.battery_energy_kwh, "kWh")}</td>
                <td>{formatValue(e.metrics.known_cost, e.currency)}{!e.metrics.cost_complete && <div className="muted">incompleto</div>}</td>
                <td>{formatValue(e.metrics.cost_per_wp, `${e.currency}/Wp`)}</td>
                <td>{e.metrics.annual_ac_energy_kwh === undefined ? <span className="muted">sin simular</span> : formatValue(e.metrics.annual_ac_energy_kwh, "kWh")}</td>
                <td>
                  <button type="button" className="secondary" onClick={() => setOpen(open === e.alternative_id ? undefined : e.alternative_id)}>Materiales</button>
                  {e.recommended
                    ? <button type="button" className="secondary" onClick={() => recommend(null)}>Quitar recomendación</button>
                    : <button type="button" disabled={e.feasibility !== "feasible"} title={e.feasibility !== "feasible" ? "Solo una alternativa factible puede recomendarse" : undefined}
                              onClick={() => recommend(e.alternative_id)}>Recomendar</button>}
                </td>
              </tr>
              {open === e.alternative_id && (
                <tr><td colSpan={9}>
                  <table className="list">
                    <thead><tr><th>Partida</th><th>Cantidad</th><th>Precio unitario</th><th>Subtotal</th><th>Estado</th><th>Fuente</th></tr></thead>
                    <tbody>
                      {e.bom.map((b, i) => (
                        <tr key={i}>
                          <td>{b.description}</td><td>{formatValue(b.quantity, b.unit)}</td><td>{formatValue(b.unit_cost)}</td>
                          <td>{formatValue(b.subtotal)}</td><td>{LINE_STATUS[b.status] ?? b.status}</td><td>{b.cost_source ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </td></tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </>
  );
}

export function Alternatives({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ alternatives: Alternative[] }>("alternative.list", { project_id: projectId }, [projectId]);
  const [editing, setEditing] = useState<Alternative>();
  const [comparison, setComparison] = useState<CalcResult>();
  const [compareError, setCompareError] = useState<EngineError>();
  const alternatives = result?.data.alternatives ?? [];

  async function compare() {
    setCompareError(undefined);
    try {
      setComparison((await call<CalcResult>("calc.alternatives", { project_id: projectId })).data);
    } catch (err) {
      setComparison(undefined);
      setCompareError(asEngineError(err));
    }
  }
  const changed = () => { reload(); setEditing(undefined); if (comparison) void compare(); };
  const evaluations = (comparison?.details as { alternatives?: Evaluation[] } | undefined)?.alternatives;

  return (
    <div>
      {!readOnly && <AlternativeForm key={editing?.alternative_id ?? "new"} projectId={projectId} editing={editing} onSaved={changed} />}
      <section className="card">
        <h3>Alternativas y lista de materiales (RF-19)</h3>
        <ErrorBox error={error} />
        {alternatives.length === 0 ? <p className="muted">Sin alternativas. La ERS pide comparar al menos tres.</p> : (
          <ul>
            {alternatives.map((a) => (
              <li key={a.alternative_id}>
                {a.name} · {a.config.module_count} módulos · {a.config.inverter_count} inversor(es){a.config.battery_id ? ` · ${a.config.battery_count} batería(s)` : ""}
                {a.recommended && " · recomendada"}
                {!readOnly && <button type="button" className="secondary" onClick={() => setEditing(a)}>Editar</button>}
              </li>
            ))}
          </ul>
        )}
        <div className="actions"><button type="button" onClick={compare} disabled={alternatives.length === 0}>Comparar alternativas</button></div>
        <ErrorBox error={compareError} />
        {evaluations && <Comparison projectId={projectId} evaluations={evaluations} onChanged={changed} />}
        {comparison && <CalcResultView result={comparison} />}
      </section>
    </div>
  );
}
