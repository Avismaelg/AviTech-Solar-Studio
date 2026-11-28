import { FormEvent, useState } from "react";
import { asEngineError, call, EngineError, Project, useQuery } from "../api";
import { ErrorBox } from "../components/Messages";
import { compact, textOrNull } from "../components/form";
import { label } from "../labels";

function NewProjectForm({ onCreated, onCancel }: { onCreated: (p: Project) => void; onCancel: () => void }) {
  const [f, setF] = useState({ name: "", client: "", contact: "", municipality: "", province: "", topology: "" });
  const [error, setError] = useState<EngineError>();
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const { data } = await call<Project>("project.create", compact({
        name: f.name.trim(),
        client: compact({ name: f.client.trim(), contact: textOrNull(f.contact) }),
        location: compact({ municipality: textOrNull(f.municipality), province: textOrNull(f.province) }),
        topology: textOrNull(f.topology),
      }));
      onCreated(data);
    } catch (err) {
      setError(asEngineError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Nuevo proyecto</h3>
      <label>Nombre del proyecto<input required value={f.name} onChange={set("name")} /></label>
      <label>Cliente<input required value={f.client} onChange={set("client")} /></label>
      <label>Contacto<input value={f.contact} onChange={set("contact")} /></label>
      <label>Municipio<input value={f.municipality} onChange={set("municipality")} /></label>
      <label>Provincia<input value={f.province} onChange={set("province")} /></label>
      <label>Topología
        <select value={f.topology} onChange={set("topology")}>
          <option value="">Sin definir</option>
          {["on_grid", "hybrid", "off_grid"].map((t) => <option key={t} value={t}>{label(t)}</option>)}
        </select>
      </label>
      <ErrorBox error={error} />
      <div className="actions">
        <button type="submit" disabled={busy}>Crear proyecto</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancelar</button>
      </div>
    </form>
  );
}

export function ProjectList({ onOpen }: { onOpen: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [archived, setArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const { result, error, loading } = useQuery<{ projects: Project[] }>(
    "project.list", compact({ query: textOrNull(query), include_archived: archived }), [query, archived],
  );

  return (
    <div className="page">
      <div className="toolbar">
        <input type="search" placeholder="Buscar por nombre, cliente o ubicación" value={query}
               onChange={(e) => setQuery(e.target.value)} aria-label="Buscar proyectos" />
        <label className="inline"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Incluir archivados</label>
        {!creating && <button onClick={() => setCreating(true)}>Nuevo proyecto</button>}
      </div>
      {creating && <NewProjectForm onCancel={() => setCreating(false)} onCreated={(p) => { setCreating(false); onOpen(p.project_id); }} />}
      <ErrorBox error={error} />
      {loading && <p className="muted">Cargando…</p>}
      {result && result.data.projects.length === 0 && (
        <p className="muted">{query ? "Ningún proyecto coincide con la búsqueda." : "Todavía no hay proyectos. Cree el primero."}</p>
      )}
      {result && result.data.projects.length > 0 && (
        <table className="list">
          <thead>
            <tr><th>Proyecto</th><th>Cliente</th><th>Ubicación</th><th>Topología</th><th>Estado</th><th>Actualizado</th></tr>
          </thead>
          <tbody>
            {result.data.projects.map((p) => (
              <tr key={p.project_id} className="clickable" onClick={() => onOpen(p.project_id)} tabIndex={0}
                  onKeyDown={(e) => e.key === "Enter" && onOpen(p.project_id)}>
                <td>{p.name} {p.archived && <span className="badge">Archivado</span>}</td>
                <td>{p.client.name}</td>
                <td>{[p.location.municipality, p.location.province].filter(Boolean).join(", ") || "—"}</td>
                <td>{label(p.topology)}</td>
                <td>{label(p.state)} · rev. {p.revision}</td>
                <td>{new Date(p.updated_at).toLocaleString("es-DO")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
