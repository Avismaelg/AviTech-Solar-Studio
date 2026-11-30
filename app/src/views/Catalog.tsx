import { FormEvent, Fragment, useState } from "react";
import { asEngineError, call, EngineError, Msg, pickFile, useQuery } from "../api";
import { ErrorBox, Warnings } from "../components/Messages";
import { numberOrNull, textOrNull } from "../components/form";
import { formatValue, label } from "../labels";

type ParamDef = {
  key: string; label: string; kind: "quantity" | "fixed_unit" | "integer" | "enum" | "boolean";
  unit_hint?: string; unit?: string; options?: string[]; required: boolean;
};
type Rules = { version: string; status: string; categories: Record<string, ParamDef[]> };
type ParamValue = { value: number | string | boolean; unit?: string };
type Revision = {
  revision: number; params: Record<string, ParamValue>; source: string; datasheet_sha256: string | null;
  change_reason: string | null; recorded_at: string; complete: boolean; missing_required: string[];
};
type Equipment = {
  equipment_id: string; category: string; manufacturer: string; model: string;
  current: Revision; revision_count: number; revisions?: Revision[];
};

export const CATEGORY: Record<string, string> = {
  pv_module: "Módulos FV", inverter: "Inversores", battery: "Baterías", protection: "Protecciones",
};

type FieldState = Record<string, { value: string; unit: string }>;

function initialFields(defs: ParamDef[], params?: Record<string, ParamValue>): FieldState {
  return Object.fromEntries(defs.map((d) => {
    const p = params?.[d.key];
    return [d.key, { value: p === undefined ? "" : String(p.value), unit: p?.unit ?? d.unit_hint ?? d.unit ?? "" }];
  }));
}

/** Form fields → catalog params. Empty fields are omitted; bad numbers raise an error (never sent as 0). */
function toParams(defs: ParamDef[], fields: FieldState): Record<string, ParamValue> {
  const out: Record<string, ParamValue> = {};
  for (const d of defs) {
    const { value, unit } = fields[d.key];
    if (value.trim() === "") continue;
    if (d.kind === "quantity") out[d.key] = { value: numberOrNull(value, d.label)!, unit: unit.trim() };
    else if (d.kind === "fixed_unit") out[d.key] = { value: numberOrNull(value, d.label)!, unit: d.unit! };
    else if (d.kind === "integer") {
      const n = numberOrNull(value, d.label)!;
      if (!Number.isInteger(n)) throw new EngineError("invalid_number", `«${d.label}» debe ser un entero.`, {}, []);
      out[d.key] = { value: n };
    } else if (d.kind === "boolean") out[d.key] = { value: value === "true" };
    else out[d.key] = { value };
  }
  return out;
}

function ParamFields({ defs, fields, setFields }: { defs: ParamDef[]; fields: FieldState; setFields: (f: FieldState) => void }) {
  const upd = (key: string, part: "value" | "unit", v: string) => setFields({ ...fields, [key]: { ...fields[key], [part]: v } });
  return (
    <>
      {defs.map((d) => (
        <label key={d.key} className={d.required ? "req" : undefined}>
          {d.label}{d.required ? " *" : ""}
          {d.kind === "enum" || d.kind === "boolean" ? (
            <select value={fields[d.key].value} onChange={(e) => upd(d.key, "value", e.target.value)}>
              <option value="">Sin dato</option>
              {(d.kind === "boolean" ? ["true", "false"] : d.options!).map((o) => (
                <option key={o} value={o}>{d.kind === "boolean" ? (o === "true" ? "Sí" : "No") : label(o)}</option>
              ))}
            </select>
          ) : (
            <span className="with-unit">
              <input inputMode="decimal" value={fields[d.key].value} onChange={(e) => upd(d.key, "value", e.target.value)} />
              {d.kind === "quantity" && <input className="unit" value={fields[d.key].unit} aria-label={`Unidad de ${d.label}`} onChange={(e) => upd(d.key, "unit", e.target.value)} />}
              {d.kind === "fixed_unit" && <span className="muted">{d.unit}</span>}
            </span>
          )}
        </label>
      ))}
    </>
  );
}

function EquipmentForm({ rules, existing, onDone, onCancel }:
  { rules: Rules; existing?: Equipment; onDone: (w: Msg[]) => void; onCancel: () => void }) {
  const [category, setCategory] = useState(existing?.category ?? "pv_module");
  const defs = rules.categories[category];
  const [manufacturer, setManufacturer] = useState(existing?.manufacturer ?? "");
  const [model, setModel] = useState(existing?.model ?? "");
  const [fields, setFields] = useState<FieldState>(initialFields(defs, existing?.current.params));
  const [source, setSource] = useState("");
  const [reason, setReason] = useState("");
  const [datasheet, setDatasheet] = useState<string | null>(null);
  const [error, setError] = useState<EngineError>();

  async function chooseDatasheet() {
    try {
      setDatasheet(await pickFile("Ficha técnica (PDF, JPG, PNG)", ["pdf", "jpg", "jpeg", "png"]));
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const params = toParams(defs, fields);
      let res;
      if (existing) {
        const changes: Record<string, ParamValue | null> = {};
        for (const d of defs) {
          const before = existing.current.params[d.key], after = params[d.key];
          if (JSON.stringify(before) !== JSON.stringify(after)) changes[d.key] = after ?? null;
        }
        res = await call("catalog.revise", { equipment_id: existing.equipment_id, changes, source: source.trim(),
          change_reason: reason.trim(), datasheet_path: datasheet });
      } else {
        res = await call("catalog.add", { category, manufacturer: manufacturer.trim(), model: model.trim(), params,
          source: source.trim(), datasheet_path: datasheet });
      }
      onDone(res.warnings);
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>{existing ? `Nueva revisión: ${existing.manufacturer} ${existing.model}` : "Agregar equipo desde su ficha técnica"}</h3>
      {!existing && (
        <>
          <label>Categoría
            <select value={category} onChange={(e) => { setCategory(e.target.value); setFields(initialFields(rules.categories[e.target.value])); }}>
              {Object.entries(CATEGORY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label>Fabricante<input required value={manufacturer} onChange={(e) => setManufacturer(e.target.value)} /></label>
          <label>Modelo<input required value={model} onChange={(e) => setModel(e.target.value)} /></label>
        </>
      )}
      <ParamFields defs={defs} fields={fields} setFields={setFields} />
      <label className="wide">Fuente (ficha, revisión, fecha o URL)<input required value={source} onChange={(e) => setSource(e.target.value)} /></label>
      {existing && <label className="wide">Motivo de la revisión<input required value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
      <div className="actions">
        <button type="button" className="secondary" onClick={chooseDatasheet}>Adjuntar ficha técnica</button>
        <span className="muted">{datasheet ?? "Sin archivo adjunto"}</span>
      </div>
      <p className="muted">* Obligatorio para que el equipo participe en selecciones validadas. Los datos deben venir de la ficha del fabricante.</p>
      <ErrorBox error={error} />
      <div className="actions">
        <button type="submit">{existing ? "Guardar revisión" : "Agregar al catálogo"}</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancelar</button>
      </div>
    </form>
  );
}

function EquipmentDetail({ id, rules, onRevise }: { id: string; rules: Rules; onRevise: (e: Equipment) => void }) {
  const { result, error } = useQuery<Equipment>("catalog.get", { equipment_id: id }, [id]);
  if (error) return <ErrorBox error={error} />;
  if (!result) return <p className="muted">Cargando…</p>;
  const eq = result.data;
  const defs = rules.categories[eq.category];
  return (
    <div className="card">
      <table className="list">
        <thead><tr><th>Parámetro</th>{eq.revisions!.map((r) => <th key={r.revision}>Rev. {r.revision}</th>)}</tr></thead>
        <tbody>
          {defs.map((d) => (
            <tr key={d.key}>
              <th>{d.label}{d.required ? " *" : ""}</th>
              {eq.revisions!.map((r) => {
                const p = r.params[d.key];
                return <td key={r.revision}>{p === undefined ? <span className="status status-missing">falta</span> : formatValue(p.value, p.unit ?? null)}</td>;
              })}
            </tr>
          ))}
          <tr><th>Fuente</th>{eq.revisions!.map((r) => <td key={r.revision}>{r.source}</td>)}</tr>
          <tr><th>Motivo</th>{eq.revisions!.map((r) => <td key={r.revision}>{r.change_reason ?? "—"}</td>)}</tr>
          <tr><th>Ficha (SHA-256)</th>{eq.revisions!.map((r) => <td key={r.revision}>{r.datasheet_sha256 ? <code>{r.datasheet_sha256.slice(0, 12)}…</code> : "—"}</td>)}</tr>
        </tbody>
      </table>
      <div className="actions"><button className="secondary" onClick={() => onRevise(eq)}>Registrar nueva revisión</button></div>
    </div>
  );
}

export function Catalog() {
  const rules = useQuery<Rules>("catalog.rules", {}, []);
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const list = useQuery<{ equipment: Equipment[] }>("catalog.list", { ...(category && { category }), ...(textOrNull(query) && { query }) }, [category, query]);
  const [mode, setMode] = useState<{ kind: "add" } | { kind: "revise"; eq: Equipment }>();
  const [open, setOpen] = useState<string>();
  const [warnings, setWarnings] = useState<Msg[]>([]);

  if (rules.error) return <div className="page"><ErrorBox error={rules.error} /></div>;
  if (!rules.result) return <p className="muted page">Cargando…</p>;
  const r = rules.result.data;
  const done = (w: Msg[]) => { setWarnings(w); setMode(undefined); list.reload(); };

  return (
    <div className="page">
      <h2>Catálogo de equipos</h2>
      <p className="muted">
        El catálogo empieza vacío: cada equipo se registra desde su ficha técnica real, con su fuente. Cambiar una ficha crea una revisión;
        las anteriores se conservan. Reglas de parámetros v{r.version} ({r.status === "draft" ? "borrador sin revisión" : r.status}).
      </p>
      <div className="toolbar">
        <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Categoría">
          <option value="">Todas las categorías</option>
          {Object.entries(CATEGORY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input type="search" placeholder="Buscar fabricante o modelo" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Buscar equipos" />
        {!mode && <button onClick={() => setMode({ kind: "add" })}>Agregar equipo</button>}
      </div>
      {mode && <EquipmentForm key={mode.kind === "revise" ? mode.eq.equipment_id : "add"} rules={r}
                              existing={mode.kind === "revise" ? mode.eq : undefined} onDone={done} onCancel={() => setMode(undefined)} />}
      <Warnings items={warnings} />
      <ErrorBox error={list.error} />
      {list.result && (list.result.data.equipment.length === 0 ? <p className="muted">No hay equipos que mostrar.</p> : (
        <table className="list">
          <thead><tr><th>Categoría</th><th>Fabricante</th><th>Modelo</th><th>Revisión</th><th>Ficha completa</th><th /></tr></thead>
          <tbody>
            {list.result.data.equipment.map((e) => (
              <Fragment key={e.equipment_id}>
                <tr>
                  <td>{CATEGORY[e.category]}</td>
                  <td>{e.manufacturer}</td>
                  <td>{e.model}</td>
                  <td>{e.current.revision}</td>
                  <td>{e.current.complete ? <span className="status status-recorded">Sí</span>
                    : <span className="status status-missing">No — faltan {e.current.missing_required.length}; no seleccionable</span>}</td>
                  <td><button className="secondary" onClick={() => setOpen(open === e.equipment_id ? undefined : e.equipment_id)}>
                    {open === e.equipment_id ? "Cerrar" : "Ver ficha"}</button></td>
                </tr>
                {open === e.equipment_id && (
                  <tr><td colSpan={6}>
                    <EquipmentDetail id={e.equipment_id} rules={r} onRevise={(eq) => setMode({ kind: "revise", eq })} />
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      ))}
    </div>
  );
}
