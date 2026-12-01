import { FormEvent, useState } from "react";
import { asEngineError, call, CalcResult, EngineError, pickFile, useQuery } from "../api";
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

function PvSimulation({ projectId, datasets }: { projectId: string; datasets: WeatherDataset[] }) {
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

export function Simulation({ projectId, readOnly }: { projectId: string; readOnly: boolean }) {
  const { result, error, reload } = useQuery<{ datasets: WeatherDataset[] }>("weather.list", { project_id: projectId }, [projectId]);
  const datasets = result?.data.datasets;
  return (
    <div>
      <WeatherDatasets projectId={projectId} readOnly={readOnly} datasets={datasets} error={error} reload={reload} />
      <PvSimulation projectId={projectId} datasets={datasets ?? []} />
    </div>
  );
}
