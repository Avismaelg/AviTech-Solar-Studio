import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, Invoice, Msg, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { ErrorBox, Warnings } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { formatValue, label } from "../labels";

const empty = { previous: "", current: "", kwh: "", demand: "", reading: "", tariff: "", charges: "", currency: "DOP" };

function AddInvoice({ projectId, onAdded }: { projectId: string; onAdded: (w: Msg[]) => void }) {
  const [f, setF] = useState(empty);
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const charges = numberOrNull(f.charges, "Importe");
      const { warnings } = await call("invoice.add", compact({
        project_id: projectId,
        previous_reading_date: f.previous,
        current_reading_date: f.current,
        energy_kwh: requiredNumber(f.kwh, "Energía"),
        demand_kw: numberOrNull(f.demand, "Demanda"),
        reading_type: textOrNull(f.reading),
        tariff_code: textOrNull(f.tariff),
        charges_total: charges,
        currency: charges === null ? null : textOrNull(f.currency),
      }));
      setF(empty);
      onAdded(warnings);
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Agregar factura</h3>
      <label>Lectura anterior<input type="date" required value={f.previous} onChange={set("previous")} /></label>
      <label>Lectura actual<input type="date" required value={f.current} onChange={set("current")} /></label>
      <label>Energía (kWh)<input required inputMode="decimal" value={f.kwh} onChange={set("kwh")} /></label>
      <label>Demanda (kW)<input inputMode="decimal" placeholder="si aplica" value={f.demand} onChange={set("demand")} /></label>
      <label>Tipo de lectura
        <select value={f.reading} onChange={set("reading")}>
          <option value="">Sin dato</option>
          <option value="actual">{label("actual")}</option>
          <option value="estimated_by_utility">{label("estimated_by_utility")}</option>
        </select>
      </label>
      <label>Tarifa (código)<input value={f.tariff} onChange={set("tariff")} /></label>
      <label>Importe total<input inputMode="decimal" value={f.charges} onChange={set("charges")} /></label>
      <label>Moneda (ISO 4217)<input maxLength={3} value={f.currency} onChange={set("currency")} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Agregar factura</button></div>
    </form>
  );
}

export function Invoices({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ invoices: Invoice[] }>("invoice.list", { project_id: projectId }, [projectId]);
  const [warnings, setWarnings] = useState<Msg[]>([]);
  const [calc, setCalc] = useState<CalcResult>();
  const [calcError, setCalcError] = useState<EngineError>();

  async function summarize() {
    setCalcError(undefined);
    try {
      setCalc((await call<CalcResult>("calc.billing_summary", { project_id: projectId })).data);
    } catch (err) {
      setCalc(undefined);
      setCalcError(asEngineError(err));
    }
  }

  return (
    <div>
      <ErrorBox error={error} />
      <Warnings items={warnings} title="Avisos de la última factura" />
      {result && (
        result.data.invoices.length === 0 ? <p className="muted">Sin facturas registradas.</p> : (
          <table className="list">
            <thead><tr><th>Período</th><th>Días</th><th>Energía</th><th>Demanda</th><th>Lectura</th><th>Tarifa</th><th>Importe</th></tr></thead>
            <tbody>
              {result.data.invoices.map((i) => (
                <tr key={i.invoice_id}>
                  <td>{i.previous_reading_date} → {i.current_reading_date}</td>
                  <td>{i.days}</td>
                  <td>{formatValue(i.energy_kwh, "kWh")}</td>
                  <td>{formatValue(i.demand_kw, i.demand_kw === null ? null : "kW")}</td>
                  <td>{label(i.reading_type)}</td>
                  <td>{i.tariff_code ?? "—"}</td>
                  <td>{i.charges_total === null ? "—" : `${formatValue(i.charges_total)} ${i.currency}`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}
      <div className="actions"><button onClick={summarize}>Calcular resumen de facturación</button></div>
      <ErrorBox error={calcError} />
      {calc && <CalcResultView result={calc} />}
      {!readOnly && <AddInvoice projectId={projectId} onAdded={(w) => { setWarnings(w); setCalc(undefined); reload(); }} />}
    </div>
  );
}
