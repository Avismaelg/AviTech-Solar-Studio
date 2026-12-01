import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { formatValue } from "../labels";

const bad = (message: string) => new EngineError("invalid_params", message, {}, []);
const lines = (text: string) => text.split("\n").map((s) => s.trim()).filter(Boolean);
const fields = (line: string) => line.split(";").map((s) => s.trim());

/** "descripción; monto; fuente" per line (fuente optional). */
export function parseCapex(text: string) {
  const items = lines(text).map((l) => {
    const [description, amount, source] = fields(l);
    if (!description || amount === undefined) throw bad(`Partida no válida: «${l}» (use descripción; monto; fuente).`);
    return compact({ description, amount: requiredNumber(amount, `Monto de «${description}»`), source: source || null });
  });
  if (items.length === 0) throw bad("Declare al menos una partida de inversión.");
  return items;
}

/** "año; monto; descripción" per line. */
export function parseReplacements(text: string) {
  return lines(text).map((l) => {
    const [year, amount, description] = fields(l);
    if (!description) throw bad(`Reposición no válida: «${l}» (use año; monto; descripción).`);
    return { year: requiredNumber(year, "Año de reposición"), amount: requiredNumber(amount, `Monto de «${description}»`), description };
  });
}

/** "límite_kWh precio" per line; the last line is "resto precio". Limits are cumulative monthly kWh. */
export function parseBlocks(text: string) {
  const rows = lines(text);
  if (rows.length === 0) throw bad("Declare los bloques de energía de la tarifa.");
  return rows.map((l, i) => {
    const [limit, price] = l.split(/\s+/);
    const last = i === rows.length - 1;
    if (price === undefined || (last ? limit.toLowerCase() !== "resto" : limit.toLowerCase() === "resto")) {
      throw bad(`Bloque no válido: «${l}». Use «límite precio» y termine con «resto precio».`);
    }
    return { up_to_kwh: last ? null : requiredNumber(limit, "Límite del bloque"), price_per_kwh: requiredNumber(price, "Precio del bloque") };
  });
}

type CashFlow = { year: number; savings: number; cash_flow: number; cumulative: number; discounted: number };
type Sensitivity = { variable: string; change_percent?: number; change_points?: number; npv: number; simple_payback: number | null };
type MonthRow = { period: string; base_import_kwh: number; system_import_kwh: number; export_kwh: number;
                  base_bill: number; system_bill: number; export_value: number };
const SENS_LABEL: Record<string, string> = { tariff_or_savings: "Tarifa / ahorro", capex: "Inversión", discount_rate: "Tasa de descuento" };

function Tables({ result }: { result: CalcResult }) {
  const d = result.details as { currency: string; cash_flows: CashFlow[]; sensitivity: Sensitivity[]; monthly_year1: MonthRow[] } | undefined;
  if (!d?.cash_flows) return null;
  const c = d.currency;
  return (
    <>
      {d.monthly_year1.length > 0 && (
        <table className="list">
          <caption>Año 1: caso base frente al sistema ({c})</caption>
          <thead><tr><th>Mes</th><th>Importado base</th><th>Importado con sistema</th><th>Exportado</th><th>Factura base</th><th>Factura con sistema</th><th>Valor exportación</th></tr></thead>
          <tbody>
            {d.monthly_year1.map((m) => (
              <tr key={m.period}>
                <td>{m.period}</td><td>{formatValue(m.base_import_kwh, "kWh")}</td><td>{formatValue(m.system_import_kwh, "kWh")}</td>
                <td>{formatValue(m.export_kwh, "kWh")}</td><td>{formatValue(m.base_bill)}</td><td>{formatValue(m.system_bill)}</td>
                <td>{formatValue(m.export_value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <table className="list">
        <caption>Flujo de caja ({c})</caption>
        <thead><tr><th>Año</th><th>Ahorro</th><th>Flujo neto</th><th>Acumulado</th><th>Descontado</th></tr></thead>
        <tbody>
          {d.cash_flows.map((r) => (
            <tr key={r.year}>
              <td>{r.year}</td><td>{formatValue(r.savings)}</td><td>{formatValue(r.cash_flow)}</td>
              <td className={r.cumulative < 0 ? "negative" : undefined}>{formatValue(r.cumulative)}</td><td>{formatValue(r.discounted)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <table className="list">
        <caption>Sensibilidad</caption>
        <thead><tr><th>Variable</th><th>Cambio</th><th>VAN ({c})</th><th>Retorno simple</th></tr></thead>
        <tbody>
          {d.sensitivity.map((s, i) => (
            <tr key={i}>
              <td>{SENS_LABEL[s.variable] ?? s.variable}</td>
              <td>{s.change_percent !== undefined ? `${s.change_percent > 0 ? "+" : ""}${s.change_percent} %` : `${(s.change_points ?? 0) > 0 ? "+" : ""}${s.change_points} p.p.`}</td>
              <td>{formatValue(s.npv)}</td>
              <td>{s.simple_payback === null ? "—" : formatValue(s.simple_payback, "años")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export function Economics({ projectId }: { projectId: string }) {
  const balances = useQuery<{ runs: CalcResult[] }>("calc.list_runs", { project_id: projectId, method_id: "hourly_energy_balance" }, [projectId]);
  const [f, setF] = useState({
    currency: "DOP", horizon: "", rate: "", rateSource: "", capex: "", om: "", omEsc: "", replacements: "",
    basis: "tariff", balance: "", declared: "", declaredSource: "",
    tariffName: "", tariffSource: "", validFrom: "", validTo: "", blockMode: "incremental", blocks: "", fixed: "",
    escalation: "", escalationSource: "", degradation: "", degradationSource: "",
    exportMode: "none", exportPrice: "", exportSource: "",
  });
  const [hasTariff, setHasTariff] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const usable = (balances.result?.data.runs ?? []).filter((r) => r.status !== "not_computable");
  const tariffBasis = f.basis === "tariff";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const tariff = tariffBasis && hasTariff ? compact({
        name: f.tariffName.trim(), source: f.tariffSource.trim(), valid_from: f.validFrom, valid_to: textOrNull(f.validTo),
        validity_confirmed: confirmed, currency: f.currency.trim(), block_mode: f.blockMode, energy_blocks: parseBlocks(f.blocks),
        fixed_charge_per_month: numberOrNull(f.fixed, "Cargo fijo mensual"),
      }) : null;
      setResult((await call<CalcResult>("calc.economics", compact({
        project_id: projectId, currency: f.currency.trim(), horizon_years: requiredNumber(f.horizon, "Horizonte"),
        discount_rate_percent: requiredNumber(f.rate, "Tasa de descuento"), discount_rate_source: textOrNull(f.rateSource),
        capex_items: parseCapex(f.capex), om_annual: numberOrNull(f.om, "O&M anual"),
        om_escalation_percent: numberOrNull(f.omEsc, "Incremento de O&M"), replacements: parseReplacements(f.replacements),
        savings_basis: f.basis,
        declared_annual_savings: tariffBasis ? null : numberOrNull(f.declared, "Ahorro anual"),
        declared_savings_source: tariffBasis ? null : textOrNull(f.declaredSource),
        balance_run_id: tariffBasis ? f.balance || null : null, tariff,
        tariff_escalation_percent: numberOrNull(f.escalation, "Incremento anual de tarifa"), escalation_source: textOrNull(f.escalationSource),
        degradation_percent_per_year: tariffBasis ? numberOrNull(f.degradation, "Degradación") : null,
        degradation_source: tariffBasis ? textOrNull(f.degradationSource) : null,
        export_compensation: tariffBasis ? compact({ mode: f.exportMode, price_per_kwh: f.exportMode === "none" ? null : numberOrNull(f.exportPrice, "Precio de exportación"),
                                                     source: f.exportMode === "none" ? null : textOrNull(f.exportSource) }) : null,
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Evaluación económica (RF-18)</h3>
      <label>Moneda (ISO 4217)<input required value={f.currency} onChange={set("currency")} /></label>
      <label>Horizonte (años)<input required inputMode="numeric" value={f.horizon} onChange={set("horizon")} /></label>
      <label>Tasa de descuento (%/año)<input required inputMode="decimal" value={f.rate} onChange={set("rate")} /></label>
      <label>Fuente de la tasa<input value={f.rateSource} onChange={set("rateSource")} /></label>
      <label className="wide">Inversión: una partida por línea «descripción; monto; fuente»
        <textarea rows={3} value={f.capex} placeholder="Módulos y estructura; 250000.00; cotización 2026-11 de …" onChange={set("capex")} />
      </label>
      <label>O&amp;M anual<input inputMode="decimal" value={f.om} onChange={set("om")} /></label>
      <label>Incremento anual de O&amp;M (%)<input inputMode="decimal" value={f.omEsc} onChange={set("omEsc")} /></label>
      <label className="wide">Reposiciones: «año; monto; descripción» por línea
        <textarea rows={2} value={f.replacements} placeholder="12; 60000; Reposición del inversor" onChange={set("replacements")} />
      </label>
      <label>Base del ahorro
        <select value={f.basis} onChange={set("basis")}>
          <option value="tariff">Tarifa sobre el balance energético</option>
          <option value="declared">Ahorro anual declarado</option>
        </select>
      </label>
      {tariffBasis ? (
        <>
          <label>Balance energético
            <select value={f.balance} onChange={set("balance")}>
              <option value="">{usable.length === 0 ? "Calcule primero el balance (pestaña Simulación)" : "Seleccione…"}</option>
              {usable.map((r) => <option key={r.run_id} value={r.run_id}>{new Date(r.created_at).toLocaleString("es-DO")}</option>)}
            </select>
          </label>
          <label className="inline"><input type="checkbox" checked={hasTariff} onChange={(e) => setHasTariff(e.target.checked)} /> Tengo la tarifa oficial aplicable</label>
          {!hasTariff && <p className="msg msg-warning">Sin tarifa no se calcula el ahorro monetario. No se proponen tarifas de ejemplo.</p>}
          {hasTariff && (
            <>
              <label>Nombre de la tarifa<input value={f.tariffName} onChange={set("tariffName")} /></label>
              <label className="wide">Fuente oficial (resolución, pliego, distribuidora)<input value={f.tariffSource} onChange={set("tariffSource")} /></label>
              <label>Vigente desde<input type="date" value={f.validFrom} onChange={set("validFrom")} /></label>
              <label>Vigente hasta (opcional)<input type="date" value={f.validTo} onChange={set("validTo")} /></label>
              <label className="inline"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> Vigencia confirmada con la fuente oficial</label>
              <label>Aplicación de los bloques
                <select value={f.blockMode} onChange={set("blockMode")}>
                  <option value="incremental">Escalonada (cada kWh al precio de su bloque)</option>
                  <option value="whole_consumption">Todo el consumo al precio del bloque alcanzado</option>
                </select>
              </label>
              <label className="wide">Bloques: «límite_kWh_mensual precio» por línea, la última «resto precio»
                <textarea rows={3} value={f.blocks} onChange={set("blocks")} />
              </label>
              <label>Cargo fijo mensual<input inputMode="decimal" value={f.fixed} onChange={set("fixed")} /></label>
            </>
          )}
          <label>Degradación FV (%/año)<input inputMode="decimal" value={f.degradation} onChange={set("degradation")} /></label>
          <label>Fuente de la degradación<input value={f.degradationSource} placeholder="garantía de la ficha" onChange={set("degradationSource")} /></label>
          <label>Exportación
            <select value={f.exportMode} onChange={set("exportMode")}>
              <option value="none">No se valora (sin regla)</option>
              <option value="price_per_kwh">Precio por kWh declarado</option>
            </select>
          </label>
          {f.exportMode !== "none" && (
            <>
              <label>Precio de exportación por kWh<input inputMode="decimal" value={f.exportPrice} onChange={set("exportPrice")} /></label>
              <label className="wide">Regla o fuente de la compensación<input value={f.exportSource} onChange={set("exportSource")} /></label>
            </>
          )}
        </>
      ) : (
        <>
          <label>Ahorro anual (año 1)<input inputMode="decimal" value={f.declared} onChange={set("declared")} /></label>
          <label className="wide">Fuente del ahorro declarado<input value={f.declaredSource} onChange={set("declaredSource")} /></label>
        </>
      )}
      <label>Incremento anual de tarifa (%)<input inputMode="decimal" value={f.escalation} onChange={set("escalation")} /></label>
      <label>Fuente del incremento<input value={f.escalationSource} onChange={set("escalationSource")} /></label>
      <p className="muted">
        Los montos se expresan en la moneda indicada y no se convierten. La medición neta y otras reglas de la distribuidora están
        pendientes de reglas revisadas; no es una oferta comercial.
      </p>
      <ErrorBox error={error ?? balances.error} />
      <div className="actions"><button type="submit">Evaluar</button></div>
      {result && <CalcResultView result={result} />}
      {result && <Tables result={result} />}
    </form>
  );
}
