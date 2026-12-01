import { CalcResult } from "../api";
import { formatValue, label } from "../labels";
import { Warnings } from "./Messages";

const HOURLY = /^hourly_energy_h(\d{2})$/;
const MONTHLY = /^ac_energy_month_(\d{2})$/;
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

function Bars({ result, pattern, count, caption, tick }:
  { result: CalcResult; pattern: RegExp; count: number; caption: string; tick: (i: number) => string }) {
  const series = result.outputs.filter((o) => pattern.test(o.name));
  if (series.length !== count) return null;
  const values = series.map((o) => Number(o.value));
  const max = Math.max(...values, 0);
  return (
    <figure className="hourly">
      <figcaption>{caption}</figcaption>
      <div className="hourly-bars" style={{ gridTemplateColumns: `repeat(${count}, 1fr)` }}>
        {values.map((v, i) => (
          <div key={i} className="hourly-col" title={`${tick(i)} — ${formatValue(v, "kWh")}`}>
            <div className="hourly-bar" style={{ height: max > 0 ? `${(v / max) * 100}%` : "0" }} />
            <span>{tick(i)}</span>
          </div>
        ))}
      </div>
    </figure>
  );
}

/** Renders the ERS Appendix A result contract. "No calculable" never shows numbers. */
export function CalcResultView({ result }: { result: CalcResult }) {
  const outputs = result.outputs.filter((o) => !HOURLY.test(o.name) && !MONTHLY.test(o.name));
  return (
    <section className={`calc calc-${result.status}`}>
      <header>
        <span className={`stamp stamp-${result.status}`}>{label(result.status)}</span>
        <span className="muted">
          {result.method.id} v{result.method.version} · motor {result.engine_version} · {new Date(result.created_at).toLocaleString("es-DO")}
        </span>
      </header>
      {result.errors.length > 0 && (
        <div className="msg msg-error">
          <strong>No se puede calcular:</strong>
          <ul>
            {result.errors.map((e, i) => (
              <li key={i}>{e.message}</li>
            ))}
          </ul>
        </div>
      )}
      {outputs.length > 0 && (
        <table className="outputs">
          <tbody>
            {outputs.map((o) => (
              <tr key={o.name}>
                <th>{label(o.name)}</th>
                <td>{formatValue(o.value, o.unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Bars result={result} pattern={HOURLY} count={24} caption="Energía por hora (kWh) — día tipo estimado"
            tick={(h) => String(h)} />
      <Bars result={result} pattern={MONTHLY} count={12} caption="Energía AC por mes (kWh) — simulación"
            tick={(m) => MONTHS[m]} />
      <Warnings items={result.assumptions} title="Supuestos" />
      <Warnings items={result.warnings} title="Advertencias" />
      <details>
        <summary>Método, fuentes y límites</summary>
        <p>{result.method.description}</p>
        <h4>Fuentes</h4>
        <ul>{result.sources.map((s, i) => <li key={i}>{s}</li>)}</ul>
        <h4>Limitaciones</h4>
        <ul>{result.constraints.map((s, i) => <li key={i}>{s}</li>)}</ul>
        <p className="muted">
          Ejecución {result.run_id} · hash de entradas <code>{result.input_hash.slice(0, 16)}…</code> · {result.inputs.length} entradas
        </p>
      </details>
    </section>
  );
}
