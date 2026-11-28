import { CalcResult } from "../api";
import { formatValue, label } from "../labels";
import { Warnings } from "./Messages";

const HOURLY = /^hourly_energy_h(\d{2})$/;

function HourlyBars({ result }: { result: CalcResult }) {
  const hourly = result.outputs.filter((o) => HOURLY.test(o.name));
  if (hourly.length !== 24) return null;
  const values = hourly.map((o) => Number(o.value));
  const max = Math.max(...values, 0);
  return (
    <figure className="hourly">
      <figcaption>Energía por hora (kWh) — día tipo estimado</figcaption>
      <div className="hourly-bars">
        {values.map((v, h) => (
          <div key={h} className="hourly-col" title={`${String(h).padStart(2, "0")}:00 — ${formatValue(v, "kWh")}`}>
            <div className="hourly-bar" style={{ height: max > 0 ? `${(v / max) * 100}%` : "0" }} />
            <span>{h}</span>
          </div>
        ))}
      </div>
    </figure>
  );
}

/** Renders the ERS Appendix A result contract. "No calculable" never shows numbers. */
export function CalcResultView({ result }: { result: CalcResult }) {
  const outputs = result.outputs.filter((o) => !HOURLY.test(o.name));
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
      <HourlyBars result={result} />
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
