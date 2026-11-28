import { FormEvent, useState } from "react";
import { asEngineError, call, EngineError, Project } from "../api";
import { ErrorBox } from "../components/Messages";
import { numberOrNull, textOrNull } from "../components/form";
import { label } from "../labels";

export function ProjectData({ project, onSaved }: { project: Project; onSaved: (p: Project) => void }) {
  const init = {
    name: project.name,
    client: project.client.name,
    contact: project.client.contact ?? "",
    address: project.location.address ?? "",
    municipality: project.location.municipality ?? "",
    province: project.location.province ?? "",
    latitude: project.location.latitude?.toString() ?? "",
    longitude: project.location.longitude?.toString() ?? "",
    objective: project.objective ?? "",
    responsible: project.responsible ?? "",
    topology: project.topology ?? "",
    reason: "",
  };
  const [f, setF] = useState(init);
  const [error, setError] = useState<EngineError>();
  const [saved, setSaved] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setSaved(false); setF({ ...f, [k]: e.target.value }); };
  const readOnly = project.archived || project.state === "approved";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const { data } = await call<Project>("project.update", {
        project_id: project.project_id,
        changes: {
          name: f.name.trim(),
          client: { name: f.client.trim(), contact: textOrNull(f.contact) },
          location: {
            address: textOrNull(f.address), municipality: textOrNull(f.municipality), province: textOrNull(f.province),
            latitude: numberOrNull(f.latitude, "Latitud"), longitude: numberOrNull(f.longitude, "Longitud"),
          },
          objective: textOrNull(f.objective),
          responsible: textOrNull(f.responsible),
          topology: textOrNull(f.topology),
        },
        reason: textOrNull(f.reason),
      });
      setSaved(true);
      onSaved(data);
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      {readOnly && <p className="msg msg-warning">Proyecto {project.archived ? "archivado" : "aprobado"}: solo lectura.</p>}
      <fieldset disabled={readOnly}>
        <label>Nombre<input required value={f.name} onChange={set("name")} /></label>
        <label>Cliente<input required value={f.client} onChange={set("client")} /></label>
        <label>Contacto<input value={f.contact} onChange={set("contact")} /></label>
        <label>Responsable<input value={f.responsible} onChange={set("responsible")} /></label>
        <label className="wide">Dirección<input value={f.address} onChange={set("address")} /></label>
        <label>Municipio<input value={f.municipality} onChange={set("municipality")} /></label>
        <label>Provincia<input value={f.province} onChange={set("province")} /></label>
        <label>Latitud (°)<input inputMode="decimal" value={f.latitude} onChange={set("latitude")} /></label>
        <label>Longitud (°)<input inputMode="decimal" value={f.longitude} onChange={set("longitude")} /></label>
        <label>Topología
          <select value={f.topology} onChange={set("topology")}>
            <option value="">Sin definir</option>
            {["on_grid", "hybrid", "off_grid"].map((t) => <option key={t} value={t}>{label(t)}</option>)}
          </select>
        </label>
        <label className="wide">Objetivo<textarea rows={2} value={f.objective} onChange={set("objective")} /></label>
        <label className="wide">Motivo del cambio (queda en la auditoría)<input value={f.reason} onChange={set("reason")} /></label>
        <ErrorBox error={error} />
        {saved && <p className="msg msg-ok">Cambios guardados.</p>}
        <div className="actions"><button type="submit">Guardar cambios</button></div>
      </fieldset>
      <p className="muted">
        UUID {project.project_id} · {label(project.state)} · revisión {project.revision}
        {project.duplicated_from && <> · duplicado de {project.duplicated_from}</>}
      </p>
    </form>
  );
}
