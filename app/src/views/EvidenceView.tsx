import { useState } from "react";
import { asEngineError, call, Evidence, EngineError, pickFile, useQuery } from "../api";
import { ErrorBox, Warnings } from "../components/Messages";
import { compact, textOrNull } from "../components/form";

export const KIND_LABEL: Record<Evidence["kind"], string> = {
  photo: "Fotografía", plan: "Plano", invoice: "Factura", document: "Documento",
};
const AVAILABILITY: Record<Evidence["availability"], string> = {
  available: "Disponible", missing: "No encontrada", corrupted: "Alterada (hash distinto)",
};

export function EvidenceView({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ evidence: Evidence[] }>("evidence.list", { project_id: projectId }, [projectId]);
  const [kind, setKind] = useState<Evidence["kind"]>("photo");
  const [description, setDescription] = useState("");
  const [addError, setAddError] = useState<EngineError>();

  async function attach() {
    setAddError(undefined);
    try {
      const path = await pickFile("Evidencia (PDF, JPG, PNG)", ["pdf", "jpg", "jpeg", "png"]);
      if (path === null) return; // cancelled: nothing to do
      await call("evidence.add", compact({ project_id: projectId, source_path: path, kind, description: textOrNull(description) }));
      setDescription("");
      reload();
    } catch (err) {
      setAddError(asEngineError(err));
    }
  }

  return (
    <div>
      <p className="muted">
        Cada archivo se copia a la carpeta de datos con su huella SHA-256. Si el archivo desaparece o cambia,
        deja de contar como respaldo y se avisa.
      </p>
      {!readOnly && (
        <div className="card record-form">
          <label>Tipo
            <select value={kind} onChange={(e) => setKind(e.target.value as Evidence["kind"])}>
              {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="wide">Descripción<input value={description} onChange={(e) => setDescription(e.target.value)} /></label>
          <div className="actions"><button onClick={attach}>Elegir archivo y adjuntar</button></div>
          <ErrorBox error={addError} />
        </div>
      )}
      <ErrorBox error={error} />
      {result && <Warnings items={result.warnings} />}
      {result && (result.data.evidence.length === 0 ? <p className="muted">Sin evidencias adjuntas.</p> : (
        <table className="list">
          <thead><tr><th>Archivo</th><th>Tipo</th><th>Descripción</th><th>Tamaño</th><th>Estado</th><th>SHA-256</th><th>Agregada</th></tr></thead>
          <tbody>
            {result.data.evidence.map((e) => (
              <tr key={e.evidence_id}>
                <td>{e.original_name}</td>
                <td>{KIND_LABEL[e.kind]}</td>
                <td>{e.description ?? "—"}</td>
                <td>{(e.size_bytes / 1024).toLocaleString("es-DO", { maximumFractionDigits: 1 })} KiB</td>
                <td><span className={e.availability === "available" ? "status status-recorded" : "status status-missing"}>{AVAILABILITY[e.availability]}</span></td>
                <td><code>{e.sha256.slice(0, 12)}…</code></td>
                <td>{new Date(e.added_at).toLocaleString("es-DO")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </div>
  );
}

/** Select of the project's available evidence, for linking a reading or an invoice. */
export function EvidenceSelect({ projectId, value, onChange }: { projectId: string; value: string; onChange: (v: string) => void }) {
  const { result } = useQuery<{ evidence: Evidence[] }>("evidence.list", { project_id: projectId }, [projectId]);
  const available = (result?.data.evidence ?? []).filter((e) => e.availability === "available");
  return (
    <label>Evidencia
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Sin evidencia</option>
        {available.map((e) => <option key={e.evidence_id} value={e.evidence_id}>{KIND_LABEL[e.kind]}: {e.original_name}</option>)}
      </select>
    </label>
  );
}
