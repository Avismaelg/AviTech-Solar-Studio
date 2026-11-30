import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, Msg, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { EquipmentSelect } from "../components/EquipmentSelect";
import { ErrorBox, Warnings } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { label } from "../labels";

type Point = [number, number];
export type Surface = {
  surface_id: string;
  name: string;
  outline: Point[];
  tilt_deg: number | null;
  azimuth_deg: number | null;
  height_m: number | null;
  edge_setback_m: number;
  provenance: string;
  exclusions: { exclusion_id: string; kind: string; polygon: Point[]; height_m: number | null }[];
};

const KIND: Record<string, string> = { obstacle: "Obstáculo", excluded_zone: "Zona excluida", walkway: "Pasillo" };

/** Rectangle (x, y, width, length) or explicit vertices "x,y; x,y; ...". */
function parseShape(mode: "rect" | "points", f: { x: string; y: string; w: string; h: string; points: string }): Point[] {
  if (mode === "rect") {
    const x = requiredNumber(f.x || "0", "X"), y = requiredNumber(f.y || "0", "Y");
    const w = requiredNumber(f.w, "Ancho"), h = requiredNumber(f.h, "Largo");
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  }
  const pts = f.points.split(";").map((s) => s.trim()).filter(Boolean).map((s, i) => {
    const [a, b] = s.split(",").map((v) => v.trim());
    return [requiredNumber(a ?? "", `Vértice ${i + 1} X`), requiredNumber(b ?? "", `Vértice ${i + 1} Y`)] as Point;
  });
  if (pts.length < 3) throw new EngineError("invalid_geometry", "Se necesitan al menos 3 vértices «x,y» separados por «;».", {}, []);
  return pts;
}

function ShapeInputs({ mode, setMode, f, set }: {
  mode: "rect" | "points"; setMode: (m: "rect" | "points") => void;
  f: { x: string; y: string; w: string; h: string; points: string }; set: (k: string) => (e: { target: { value: string } }) => void;
}) {
  return (
    <>
      <label>Forma
        <select value={mode} onChange={(e) => setMode(e.target.value as "rect" | "points")}>
          <option value="rect">Rectángulo</option>
          <option value="points">Polígono (vértices)</option>
        </select>
      </label>
      {mode === "rect" ? (
        <>
          <label>X origen (m)<input inputMode="decimal" value={f.x} placeholder="0" onChange={set("x")} /></label>
          <label>Y origen (m)<input inputMode="decimal" value={f.y} placeholder="0" onChange={set("y")} /></label>
          <label>Ancho (m)<input required inputMode="decimal" value={f.w} onChange={set("w")} /></label>
          <label>Largo (m)<input required inputMode="decimal" value={f.h} onChange={set("h")} /></label>
        </>
      ) : (
        <label className="wide">Vértices en metros («x,y; x,y; …»)<input required value={f.points} placeholder="0,0; 10,0; 10,8; 0,8" onChange={set("points")} /></label>
      )}
    </>
  );
}

/** 2D sketch to scale (1 SVG unit = 1 m), Y up. */
export function SurfaceSketch({ s, modules }: { s: Surface; modules?: Point[][] }) {
  const all = [s.outline, ...s.exclusions.map((e) => e.polygon)].flat();
  const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const w = maxX - minX || 1, h = maxY - minY || 1, pad = Math.max(w, h) * 0.06;
  const pts = (poly: Point[]) => poly.map(([x, y]) => `${x},${maxY - (y - minY)}`).join(" ");
  const bar = Math.pow(10, Math.floor(Math.log10(w))); // scale bar: 1, 10, 100 m...
  return (
    <svg className="sketch" viewBox={`${minX - pad} ${minY - pad} ${w + 2 * pad} ${h + 3 * pad}`} role="img"
         aria-label={`Croquis de ${s.name}: ${w.toFixed(2)} × ${h.toFixed(2)} m`}>
      <polygon points={pts(s.outline)} className="sk-outline" />
      {s.exclusions.map((e) => <polygon key={e.exclusion_id} points={pts(e.polygon)} className={`sk-excl sk-${e.kind}`}><title>{KIND[e.kind]}</title></polygon>)}
      {modules?.map((m, i) => <polygon key={i} points={pts(m)} className="sk-module" />)}
      <line x1={minX} y1={maxY + pad * 1.6} x2={minX + bar} y2={maxY + pad * 1.6} className="sk-scale" />
      <text x={minX} y={maxY + pad * 2.6} className="sk-text" fontSize={pad * 0.9}>{bar} m</text>
    </svg>
  );
}

function AddSurface({ projectId, onAdded }: { projectId: string; onAdded: () => void }) {
  const [mode, setMode] = useState<"rect" | "points">("rect");
  const [f, setF] = useState({ name: "", x: "", y: "", w: "", h: "", points: "", tilt: "", azimuth: "", height: "", setback: "", provenance: "measured", notes: "" });
  const [error, setError] = useState<EngineError>();
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      await call("surface.add", compact({
        project_id: projectId, name: f.name.trim(), outline: parseShape(mode, f),
        tilt_deg: numberOrNull(f.tilt, "Inclinación"), azimuth_deg: numberOrNull(f.azimuth, "Azimut"),
        height_m: numberOrNull(f.height, "Altura"), edge_setback_m: numberOrNull(f.setback, "Distancia a bordes"),
        provenance: f.provenance, notes: textOrNull(f.notes),
      }));
      onAdded();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Agregar superficie</h3>
      <label>Nombre<input required value={f.name} onChange={set("name")} /></label>
      <ShapeInputs mode={mode} setMode={setMode} f={f} set={set} />
      <label>Inclinación (°)<input inputMode="decimal" value={f.tilt} onChange={set("tilt")} /></label>
      <label>Azimut (°, 180 = sur)<input inputMode="decimal" value={f.azimuth} onChange={set("azimuth")} /></label>
      <label>Altura (m)<input inputMode="decimal" value={f.height} onChange={set("height")} /></label>
      <label>Distancia a bordes (m)<input inputMode="decimal" value={f.setback} placeholder="0" onChange={set("setback")} /></label>
      <label>Procedencia
        <select value={f.provenance} onChange={set("provenance")}>
          {["measured", "documentary", "estimated"].map((p) => <option key={p} value={p}>{label(p)}</option>)}
        </select>
      </label>
      <p className="muted">Medidas en el plano de la superficie (no en proyección horizontal). La estructura queda pendiente de validación.</p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Agregar superficie</button></div>
    </form>
  );
}

function AddExclusion({ surfaceId, onAdded }: { surfaceId: string; onAdded: (w: Msg[]) => void }) {
  const [mode, setMode] = useState<"rect" | "points">("rect");
  const [f, setF] = useState({ kind: "obstacle", x: "", y: "", w: "", h: "", points: "", height: "" });
  const [error, setError] = useState<EngineError>();
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const { warnings } = await call("surface.add_exclusion", compact({
        surface_id: surfaceId, kind: f.kind, polygon: parseShape(mode, f), height_m: numberOrNull(f.height, "Altura"),
      }));
      onAdded(warnings);
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <form className="record-form" onSubmit={submit}>
      <label>Tipo
        <select value={f.kind} onChange={set("kind")}>
          {Object.entries(KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <ShapeInputs mode={mode} setMode={setMode} f={f} set={set} />
      <label>Altura (m)<input inputMode="decimal" value={f.height} onChange={set("height")} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Agregar exclusión</button></div>
    </form>
  );
}

function LayoutForm({ surfaceId, onResult }: { surfaceId: string; onResult: (r: CalcResult | undefined) => void }) {
  const [module, setModule] = useState("");
  const [f, setF] = useState({ rows: "", cols: "", required: "", orientation: "both" });
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      onResult((await call<CalcResult>("calc.module_layout", compact({
        surface_id: surfaceId, equipment_id: module,
        row_spacing_m: requiredNumber(f.rows, "Separación entre filas"),
        column_spacing_m: requiredNumber(f.cols, "Separación entre columnas"),
        required_modules: numberOrNull(f.required, "Módulos requeridos"),
        orientations: f.orientation === "both" ? ["portrait", "landscape"] : [f.orientation],
      }))).data);
    } catch (err) {
      onResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="record-form" onSubmit={submit}>
      <EquipmentSelect category="pv_module" label="Módulo (catálogo)" value={module} onChange={setModule} />
      <label>Separación entre filas (m)<input required inputMode="decimal" value={f.rows} onChange={set("rows")} /></label>
      <label>Separación entre columnas (m)<input required inputMode="decimal" value={f.cols} onChange={set("cols")} /></label>
      <label>Orientación
        <select value={f.orientation} onChange={set("orientation")}>
          <option value="both">Probar ambas</option><option value="portrait">Vertical</option><option value="landscape">Horizontal</option>
        </select>
      </label>
      <label>Módulos requeridos (opcional)<input inputMode="numeric" value={f.required} onChange={set("required")} /></label>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Calcular distribución</button></div>
    </form>
  );
}

function SurfaceCard({ s, readOnly, onChanged }: { s: Surface; readOnly: boolean; onChanged: () => void }) {
  const [adding, setAdding] = useState(false);
  const [laying, setLaying] = useState(false);
  const [layout, setLayout] = useState<CalcResult>();
  const [warnings, setWarnings] = useState<Msg[]>([]);
  const [calc, setCalc] = useState<CalcResult>();
  const [calcError, setCalcError] = useState<EngineError>();

  async function area() {
    setCalcError(undefined);
    try {
      setCalc((await call<CalcResult>("calc.surface_area", { surface_id: s.surface_id })).data);
    } catch (err) {
      setCalc(undefined);
      setCalcError(asEngineError(err));
    }
  }

  return (
    <section className="card surface-card">
      <div className="surface-head">
        <div>
          <h3>{s.name}</h3>
          <div className="muted">
            Inclinación {s.tilt_deg ?? "—"}° · azimut {s.azimuth_deg ?? "—"}° · altura {s.height_m ?? "—"} m ·
            distancia a bordes {s.edge_setback_m} m · {label(s.provenance)} · estructura pendiente de validación
          </div>
          {s.exclusions.length > 0 && (
            <ul className="muted">{s.exclusions.map((e) => <li key={e.exclusion_id}>{KIND[e.kind]}: {e.polygon.map((p) => `(${p[0]}, ${p[1]})`).join(" ")}</li>)}</ul>
          )}
        </div>
        <SurfaceSketch s={s} modules={(layout?.details?.modules as Point[][] | undefined)} />
      </div>
      <div className="actions">
        <button onClick={area}>Calcular área neta</button>
        {!readOnly && <button className="secondary" onClick={() => setAdding(!adding)}>{adding ? "Cerrar" : "Agregar exclusión"}</button>}
        <button className="secondary" onClick={() => setLaying(!laying)}>{laying ? "Cerrar distribución" : "Distribuir módulos"}</button>
      </div>
      {laying && <LayoutForm surfaceId={s.surface_id} onResult={setLayout} />}
      {layout && <CalcResultView result={layout} />}
      {adding && <AddExclusion surfaceId={s.surface_id} onAdded={(w) => { setWarnings(w); setAdding(false); setCalc(undefined); setLayout(undefined); onChanged(); }} />}
      <Warnings items={warnings} />
      <ErrorBox error={calcError} />
      {calc && <CalcResultView result={calc} />}
    </section>
  );
}

export function Surfaces({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ surfaces: Surface[] }>("surface.list", { project_id: projectId }, [projectId]);
  return (
    <div>
      <ErrorBox error={error} />
      {result && result.data.surfaces.length === 0 && <p className="muted">Sin superficies registradas.</p>}
      {result?.data.surfaces.map((s) => <SurfaceCard key={s.surface_id} s={s} readOnly={readOnly} onChanged={reload} />)}
      {!readOnly && <AddSurface projectId={projectId} onAdded={reload} />}
    </div>
  );
}
