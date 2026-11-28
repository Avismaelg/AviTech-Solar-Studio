import { useState } from "react";
import { asEngineError, call, CalcResult, EngineError } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { ErrorBox } from "../components/Messages";
import { label } from "../labels";

const ORDER = { blocking: 0, warning: 1, info: 2 } as const;

export function Diagnosis({ projectId }: { projectId: string }) {
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();

  async function run() {
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.diagnosis", { project_id: projectId })).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  const findings = [...(result?.findings ?? [])].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
  return (
    <div>
      <p className="muted">
        El diagnóstico revisa datos faltantes, la verificación de la puesta a tierra y la coherencia de los datos registrados.
        No aplica umbrales normativos ni emite un diagnóstico definitivo.
      </p>
      <div className="actions"><button onClick={run}>Ejecutar diagnóstico</button></div>
      <ErrorBox error={error} />
      {findings.length > 0 && (
        <ul className="findings">
          {findings.map((f) => (
            <li key={f.finding_id} className={`finding finding-${f.severity}`}>
              <span className={`badge badge-${f.severity}`}>{label(f.severity)}</span>
              <div>
                <strong>{f.message}</strong>
                <div className="muted">Causa: {f.cause}{f.evidence_request && " · Se solicita evidencia adicional"}</div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {result && <CalcResultView result={result} />}
    </div>
  );
}
