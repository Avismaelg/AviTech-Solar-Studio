import { useState } from "react";
import { asEngineError, call, EngineError, Project, useQuery } from "../api";
import { ErrorBox } from "../components/Messages";
import { label } from "../labels";
import { Alternatives } from "./Alternatives";
import { Diagnosis } from "./Diagnosis";
import { Economics } from "./Economics";
import { Electrical } from "./Electrical";
import { EvidenceView } from "./EvidenceView";
import { Invoices } from "./Invoices";
import { Loads } from "./Loads";
import { ProjectData } from "./ProjectData";
import { Simulation } from "./Simulation";
import { Sizing } from "./Sizing";
import { Surfaces } from "./Surfaces";
import { Survey } from "./Survey";

const TABS = [
  ["data", "Datos del proyecto"],
  ["survey", "Levantamiento"],
  ["evidence", "Evidencias"],
  ["loads", "Cargas"],
  ["invoices", "Facturas"],
  ["surfaces", "Superficies"],
  ["sizing", "Dimensionamiento"],
  ["electrical", "Eléctrico"],
  ["simulation", "Simulación"],
  ["economics", "Economía"],
  ["alternatives", "Alternativas"],
  ["diagnosis", "Diagnóstico"],
] as const;
type Tab = (typeof TABS)[number][0];

export function ProjectDetail({ projectId, onBack, onOpen }:
  { projectId: string; onBack: () => void; onOpen: (id: string) => void }) {
  const { result, error, reload } = useQuery<Project>("project.get", { project_id: projectId }, [projectId]);
  const [tab, setTab] = useState<Tab>("data");
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [actionError, setActionError] = useState<EngineError>();

  if (error) return <div className="page"><ErrorBox error={error} /><button onClick={onBack}>Volver</button></div>;
  if (!result) return <p className="muted page">Cargando…</p>;
  const p = result.data;
  const readOnly = p.archived || p.state === "approved";

  async function duplicate() {
    setActionError(undefined);
    try {
      onOpen((await call<Project>("project.duplicate", { project_id: projectId })).data.project_id);
    } catch (err) {
      setActionError(asEngineError(err));
    }
  }

  async function archive() {
    setActionError(undefined);
    try {
      await call<Project>("project.archive", { project_id: projectId });
      setConfirmArchive(false);
      reload();
    } catch (err) {
      setActionError(asEngineError(err));
    }
  }

  return (
    <div className="page">
      <div className="project-head">
        <button className="secondary" onClick={onBack}>← Proyectos</button>
        <div>
          <h2>{p.name} {p.archived && <span className="badge">Archivado</span>}</h2>
          <div className="muted">{p.client.name} · {label(p.topology)} · {label(p.state)} · revisión {p.revision}</div>
        </div>
        <div className="actions">
          <button className="secondary" onClick={duplicate}>Duplicar</button>
          {!p.archived && !confirmArchive && <button className="secondary" onClick={() => setConfirmArchive(true)}>Archivar</button>}
          {confirmArchive && (
            <span className="confirm">
              ¿Archivar? Quedará en solo lectura.
              <button className="danger" onClick={archive}>Sí, archivar</button>
              <button className="secondary" onClick={() => setConfirmArchive(false)}>No</button>
            </span>
          )}
        </div>
      </div>
      <ErrorBox error={actionError} />
      <nav className="tabs" role="tablist">
        {TABS.map(([id, text]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "tab active" : "tab"} onClick={() => setTab(id)}>
            {text}
          </button>
        ))}
      </nav>
      {tab === "data" && <ProjectData key={p.updated_at} project={p} onSaved={reload} />}
      {tab === "survey" && <Survey projectId={projectId} readOnly={readOnly} />}
      {tab === "evidence" && <EvidenceView projectId={projectId} readOnly={readOnly} />}
      {tab === "loads" && <Loads projectId={projectId} readOnly={readOnly} />}
      {tab === "invoices" && <Invoices projectId={projectId} readOnly={readOnly} />}
      {tab === "diagnosis" && <Diagnosis projectId={projectId} />}
      {tab === "surfaces" && <Surfaces projectId={projectId} readOnly={readOnly} />}
      {tab === "sizing" && <Sizing projectId={projectId} />}
      {tab === "electrical" && <Electrical projectId={projectId} />}
      {tab === "simulation" && <Simulation projectId={projectId} readOnly={readOnly} />}
      {tab === "economics" && <Economics projectId={projectId} />}
      {tab === "alternatives" && <Alternatives projectId={projectId} readOnly={readOnly} />}
    </div>
  );
}
