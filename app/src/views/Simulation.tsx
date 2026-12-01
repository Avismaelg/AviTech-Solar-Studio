import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, pickFile, ProfileSummary, useQuery } from "../api";
import { CalcResultView } from "../components/CalcResultView";
import { EquipmentSelect } from "../components/EquipmentSelect";
import { ErrorBox } from "../components/Messages";
import { compact, numberOrNull, requiredNumber, textOrNull } from "../components/form";
import { formatValue, label } from "../labels";

export type WeatherDataset = {
  weather_id: string;
  name: string;
  file_format: "epw" | "csv";
  kind: "typical_year" | "historical";
  source_description: string;
  latitude_deg: number;
  longitude_deg: number;
  elevation_m: number;
  utc_offset_hours: number;
  timezone: string | null;
  interval_count: number;
  first_interval_start_utc: string;
  last_interval_end_utc: string;
  ghi_insolation_kwh_m2: number;
  temp_air_mean_c: number;
  source_filename: string;
  source_sha256: string;
  provenance: string;
};

function WeatherImport({ projectId, onImported }: { projectId: string; onImported: () => void }) {
  const [f, setF] = useState({ format: "epw", kind: "typical_year", name: "", source: "", provenance: "documentary",
                               lat: "", lon: "", elev: "", timezone: "America/Santo_Domingo", convention: "interval_start" });
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const csv = f.format === "csv";

  async function importFile() {
    setError(undefined);
    try {
      if (!f.source.trim()) throw new EngineError("invalid_params", "Indique la fuente de los datos meteorológicos.", {}, []);
      const site = csv ? {
        latitude_deg: requiredNumber(f.lat, "Latitud"), longitude_deg: requiredNumber(f.lon, "Longitud"),
        elevation_m: requiredNumber(f.elev, "Elevación"), timezone: f.timezone.trim(), timestamp_convention: f.convention,
      } : {};
      const path = await pickFile(csv ? "CSV meteorológico horario" : "Archivo EPW", [csv ? "csv" : "epw"]);
      if (path === null) return;
      await call("weather.import", compact({
        project_id: projectId, source_path: path, file_format: f.format, kind: f.kind, name: textOrNull(f.name),
        source_description: f.source.trim(), provenance: f.provenance, ...site,
      }));
      onImported();
    } catch (err) {
      setError(asEngineError(err));
    }
  }

  return (
    <div className="form-grid">
      <label>Formato
        <select value={f.format} onChange={set("format")}>
          <option value="epw">EPW (EnergyPlus; p. ej. exportado de PVGIS)</option>
          <option value="csv">CSV horario documentado</option>
        </select>
      </label>
      <label>Tipo de datos
        <select value={f.kind} onChange={set("kind")}>
          <option value="typical_year">{label("typical_year")} (8760 h)</option>
          <option value="historical">{label("historical")} (calendario real)</option>
        </select>
      </label>
      <label>Nombre<input value={f.name} placeholder="nombre del archivo" onChange={set("name")} /></label>
      <label>Procedencia
        <select value={f.provenance} onChange={set("provenance")}>
          <option value="documentary">{label("documentary")}</option>
          <option value="measured">{label("measured")}</option>
        </select>
      </label>
      <label className="wide">Fuente de los datos (servicio, base de datos, período y fecha de descarga)
        <input required value={f.source} onChange={set("source")} />
      </label>
      {csv && (
        <>
          <label>Latitud (°)<input inputMode="decimal" value={f.lat} onChange={set("lat")} /></label>
          <label>Longitud (°, oeste negativa)<input inputMode="decimal" value={f.lon} onChange={set("lon")} /></label>
          <label>Elevación (m)<input inputMode="decimal" value={f.elev} onChange={set("elev")} /></label>
          <label>Zona horaria (IANA)<input value={f.timezone} onChange={set("timezone")} /></label>
          <label>La marca de tiempo indica
            <select value={f.convention} onChange={set("convention")}>
              <option value="interval_start">Inicio de la hora</option>
              <option value="interval_end">Fin de la hora</option>
            </select>
          </label>
        </>
      )}
      <ErrorBox error={error} />
      <div className="actions">
        <button onClick={importFile}>Elegir archivo e importar</button>
        <span className="muted">
          {csv ? "Encabezado exacto «timestamp,ghi,dni,dhi,temp_air,wind_speed» (W/m², °C, m/s); medias horarias. "
               : "El EPW aporta ubicación, elevación y zona horaria en su cabecera. "}
          Un año típico incompleto o con huecos se rechaza; no se rellenan datos.
        </span>
      </div>
    </div>
  );
}

function WeatherDatasets({ projectId, readOnly, datasets, error, reload }:
  { projectId: string; readOnly: boolean; datasets?: WeatherDataset[]; error?: EngineError; reload: () => void }) {
  return (
    <section className="card">
      <h3>Datos meteorológicos (RF-16)</h3>
      {!readOnly && <WeatherImport projectId={projectId} onImported={reload} />}
      <ErrorBox error={error} />
      {datasets && (datasets.length === 0 ? <p className="muted">Sin datos meteorológicos importados.</p> : (
        <table className="list">
          <thead><tr><th>Conjunto</th><th>Tipo</th><th>Ubicación</th><th>Período (UTC)</th><th>Horas</th><th>GHI</th><th>T media</th><th>Fuente</th></tr></thead>
          <tbody>
            {datasets.map((d) => (
              <tr key={d.weather_id}>
                <td>{d.name}<div className="muted">{d.source_filename} · {d.file_format.toUpperCase()} · sha256 {d.source_sha256.slice(0, 10)}…</div></td>
                <td>{label(d.kind)}</td>
                <td>{formatValue(d.latitude_deg)}°, {formatValue(d.longitude_deg)}° · {formatValue(d.elevation_m, "m")}
                  <div className="muted">{d.timezone ?? `UTC${d.utc_offset_hours >= 0 ? "+" : ""}${d.utc_offset_hours}`}</div></td>
                <td>{d.first_interval_start_utc} → {d.last_interval_end_utc}</td>
                <td>{d.interval_count}</td>
                <td>{formatValue(d.ghi_insolation_kwh_m2, "kWh/m²")}</td>
                <td>{formatValue(d.temp_air_mean_c, "°C")}</td>
                <td>{d.source_description}<div className="muted">{label(d.provenance)}</div></td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </section>
  );
}

const MOUNTINGS = ["close_mount_glass_glass", "open_rack_glass_glass", "open_rack_glass_polymer", "insulated_back_glass_polymer"];

function PvSimulation({ projectId, datasets, onDone }: { projectId: string; datasets: WeatherDataset[]; onDone: () => void }) {
  const [weather, setWeather] = useState("");
  const [module, setModule] = useState("");
  const [inverter, setInverter] = useState("");
  const [f, setF] = useState({ modules: "", inverters: "1", tilt: "", azimuth: "180", orientationProv: "measured",
                               albedo: "", albedoSource: "", mounting: MOUNTINGS[0], losses: "", lossesSource: "" });
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      setResult((await call<CalcResult>("calc.pv_simulation", compact({
        project_id: projectId, weather_id: weather, module_id: module, inverter_id: inverter,
        modules_count: requiredNumber(f.modules, "Número de módulos"),
        inverter_count: numberOrNull(f.inverters, "Número de inversores"),
        tilt_deg: requiredNumber(f.tilt, "Inclinación"), azimuth_deg: requiredNumber(f.azimuth, "Azimut"),
        orientation_provenance: f.orientationProv,
        albedo: requiredNumber(f.albedo, "Albedo"), albedo_source: f.albedoSource.trim(),
        mounting: f.mounting,
        system_losses_percent: requiredNumber(f.losses, "Pérdidas del sistema"), losses_source: f.lossesSource.trim(),
      }))).data);
      onDone();
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Simulación horaria FV (RF-16)</h3>
      <label>Datos meteorológicos
        <select required value={weather} onChange={(e) => setWeather(e.target.value)}>
          <option value="">{datasets.length === 0 ? "Importe primero un archivo meteorológico" : "Seleccione…"}</option>
          {datasets.map((d) => <option key={d.weather_id} value={d.weather_id}>{d.name} ({label(d.kind)})</option>)}
        </select>
      </label>
      <EquipmentSelect category="pv_module" label="Módulo" value={module} onChange={setModule} />
      <EquipmentSelect category="inverter" label="Inversor" value={inverter} onChange={setInverter} />
      <label>Número de módulos<input required inputMode="numeric" value={f.modules} onChange={set("modules")} /></label>
      <label>Número de inversores<input inputMode="numeric" value={f.inverters} onChange={set("inverters")} /></label>
      <label>Inclinación (°)<input required inputMode="decimal" value={f.tilt} onChange={set("tilt")} /></label>
      <label>Azimut (°, 180 = sur)<input required inputMode="decimal" value={f.azimuth} onChange={set("azimuth")} /></label>
      <label>Procedencia de la orientación
        <select value={f.orientationProv} onChange={set("orientationProv")}>
          {["measured", "documentary", "estimated"].map((p) => <option key={p} value={p}>{label(p)}</option>)}
        </select>
      </label>
      <label>Montaje (temperatura de célula)
        <select value={f.mounting} onChange={set("mounting")}>
          {MOUNTINGS.map((m) => <option key={m} value={m}>{label(m)}</option>)}
        </select>
      </label>
      <label>Albedo del suelo (0–1)<input required inputMode="decimal" value={f.albedo} onChange={set("albedo")} /></label>
      <label className="wide">Fuente del albedo<input required value={f.albedoSource} onChange={set("albedoSource")} /></label>
      <label>Pérdidas del sistema (%)<input required inputMode="decimal" value={f.losses} placeholder="suciedad, cableado, desajuste…" onChange={set("losses")} /></label>
      <label className="wide">Fuente o desglose de las pérdidas<input required value={f.lossesSource} onChange={set("lossesSource")} /></label>
      <p className="muted">
        No se proponen valores por defecto: el albedo y las pérdidas se declaran con su fuente. Sin sombreado modelado.
        El inversor necesita eficiencia ponderada o máxima en su ficha.
      </p>
      <ErrorBox error={error} />
      <div className="actions"><button type="submit">Simular</button></div>
      {result && <CalcResultView result={result} />}
    </form>
  );
}

const out = (r: CalcResult, name: string) => r.outputs.find((o) => o.name === name)?.value;
const when = (r: CalcResult) => new Date(r.created_at).toLocaleString("es-DO");

/** "18:00-22:00; 06:00-08:00" → daily windows. Throws instead of guessing. */
export function parseWindows(text: string): { from: string; to: string }[] {
  return text.split(";").map((s) => s.trim()).filter(Boolean).map((s) => {
    const m = /^(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})$/.exec(s);
    if (!m) throw new EngineError("invalid_schedule", `Ventana de apagón no válida: «${s}» (use HH:MM-HH:MM).`, {}, []);
    return { from: m[1], to: m[2] };
  });
}

/** One event per line: "2023-06-01T08:00 2023-06-01T12:00" (local time). */
export function parseEvents(text: string): { start: string; end: string }[] {
  return text.split("\n").map((s) => s.trim()).filter(Boolean).map((s) => {
    const parts = s.split(/\s+/);
    if (parts.length !== 2) {
      throw new EngineError("invalid_schedule", `Apagón no válido: «${s}» (inicio y fin separados por un espacio).`, {}, []);
    }
    return { start: parts[0], end: parts[1] };
  });
}

function EnergyBalance({ projectId, refresh }: { projectId: string; refresh: number }) {
  const pvRuns = useQuery<{ runs: CalcResult[] }>("calc.list_runs", { project_id: projectId, method_id: "pv_hourly_simulation" }, [projectId, refresh]);
  const loadRuns = useQuery<{ runs: CalcResult[] }>("calc.list_runs", { project_id: projectId, method_id: "estimated_daily_load_profile" }, [projectId]);
  const profiles = useQuery<{ profiles: ProfileSummary[] }>("profile.list", { project_id: projectId }, [projectId]);
  const [pvRun, setPvRun] = useState("");
  const [load, setLoad] = useState("");
  const [battery, setBattery] = useState("");
  const [f, setF] = useState({ count: "1", soc0: "", socMax: "", windows: "", events: "", source: "" });
  const [exportAllowed, setExportAllowed] = useState(false);
  const [result, setResult] = useState<CalcResult>();
  const [error, setError] = useState<EngineError>();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const usablePv = (pvRuns.result?.data.runs ?? []).filter((r) => r.status !== "not_computable");
  const usableLoad = (loadRuns.result?.data.runs ?? []).filter((r) => r.status !== "not_computable");
  const measured = profiles.result?.data.profiles ?? [];

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(undefined);
    try {
      const [kind, id] = load.split(":");
      setResult((await call<CalcResult>("calc.energy_balance", compact({
        project_id: projectId, pv_run_id: pvRun,
        load_run_id: kind === "run" ? id : null, load_profile_id: kind === "profile" ? id : null,
        battery_id: battery || null, battery_count: battery ? requiredNumber(f.count, "Número de baterías") : null,
        initial_soc_percent: battery ? numberOrNull(f.soc0, "SOC inicial") : null,
        max_soc_percent: battery ? numberOrNull(f.socMax, "SOC máximo") : null,
        dispatch_strategy: "self_consumption", export_allowed: exportAllowed,
        daily_outage_windows: parseWindows(f.windows), outage_events: parseEvents(f.events),
        outage_source: textOrNull(f.source),
      }))).data);
    } catch (err) {
      setResult(undefined);
      setError(asEngineError(err));
    }
  }

  return (
    <form className="card form-grid" onSubmit={submit}>
      <h3>Balance energético y apagones (RF-17)</h3>
      <label>Simulación FV
        <select required value={pvRun} onChange={(e) => setPvRun(e.target.value)}>
          <option value="">{usablePv.length === 0 ? "Simule primero la producción FV" : "Seleccione…"}</option>
          {usablePv.map((r) => (
            <option key={r.run_id} value={r.run_id}>
              {when(r)} · {formatValue(out(r, "dc_nameplate_power"), "kWp")} · {formatValue(out(r, "annual_ac_energy") ?? out(r, "period_ac_energy"), "kWh")}
            </option>
          ))}
        </select>
      </label>
      <label>Perfil de consumo
        <select required value={load} onChange={(e) => setLoad(e.target.value)}>
          <option value="">{usableLoad.length + measured.length === 0
            ? "Calcule un perfil estimado o importe uno medido (pestaña Cargas)" : "Seleccione…"}</option>
          {usableLoad.map((r) => (
            <option key={r.run_id} value={`run:${r.run_id}`}>Estimado · {when(r)} · {formatValue(out(r, "daily_energy"), "kWh/d")}</option>
          ))}
          {measured.map((p) => <option key={p.profile_id} value={`profile:${p.profile_id}`}>Medido · {p.name}</option>)}
        </select>
      </label>
      <EquipmentSelect category="battery" label="Batería (opcional)" value={battery} onChange={setBattery} optional />
      {battery && (
        <>
          <label>Número de baterías<input inputMode="numeric" value={f.count} onChange={set("count")} /></label>
          <label>SOC inicial (%)<input inputMode="decimal" placeholder="mínimo de la ficha" value={f.soc0} onChange={set("soc0")} /></label>
          <label>SOC máximo (%)<input inputMode="decimal" placeholder="100" value={f.socMax} onChange={set("socMax")} /></label>
        </>
      )}
      <label className="inline"><input type="checkbox" checked={exportAllowed} onChange={(e) => setExportAllowed(e.target.checked)} /> Se permite exportar a la red</label>
      <label className="wide">Apagones diarios (hora local)<input value={f.windows} placeholder="18:00-22:00; 06:00-08:00" onChange={set("windows")} /></label>
      <label className="wide">Apagones concretos (uno por línea: inicio fin)
        <textarea rows={2} value={f.events} placeholder="2023-06-01T08:00 2023-06-01T12:00" onChange={set("events")} />
      </label>
      <label className="wide">Fuente de los apagones<input value={f.source} placeholder="programa de la distribuidora, registro del cliente…" onChange={set("source")} /></label>
      <p className="muted">
        Despacho de autoconsumo: FV a la carga, excedente a la batería y luego a la red (o se recorta); la batería no se carga
        desde la red. Sin batería, un sistema conectado a red no alimenta cargas durante un apagón. En un año típico, las
        fechas de los apagones concretos usan el año nominal de la simulación.
      </p>
      <ErrorBox error={error ?? pvRuns.error ?? loadRuns.error ?? profiles.error} />
      <div className="actions"><button type="submit">Calcular balance</button></div>
      {result && <CalcResultView result={result} />}
    </form>
  );
}

export function Simulation({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ datasets: WeatherDataset[] }>("weather.list", { project_id: projectId }, [projectId]);
  const [refresh, setRefresh] = useState(0);
  const datasets = result?.data.datasets;
  return (
    <div>
      <WeatherDatasets projectId={projectId} readOnly={readOnly} datasets={datasets} error={error} reload={reload} />
      <PvSimulation projectId={projectId} datasets={datasets ?? []} onDone={() => setRefresh((n) => n + 1)} />
      <EnergyBalance projectId={projectId} refresh={refresh} />
    </div>
  );
}
