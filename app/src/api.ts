// Engine access (contract v1, ADR-0002). Every call goes through the Rust shell to the Python engine.
// Types mirror engine/src/ases_engine/contracts/v1; generating them from the schemas is [PENDIENTE].
import { invoke } from "@tauri-apps/api/core";
import { useCallback, useEffect, useState } from "react";

export type Msg = { code: string; message: string; details?: Record<string, unknown> };

type Envelope<T> = {
  contract_version: string;
  request_id: string | null;
  engine_version: string;
  status: "ok" | "error";
  data?: T;
  error?: { code: string; message: string; details: Record<string, unknown> };
  warnings: Msg[];
};

export class EngineError extends Error {
  constructor(
    public code: string,
    message: string,
    public details: Record<string, unknown>,
    public warnings: Msg[],
  ) {
    super(message);
  }
}

export type Result<T> = { data: T; warnings: Msg[] };

export async function call<T>(command: string, params: Record<string, unknown> = {}): Promise<Result<T>> {
  let env: Envelope<T>;
  try {
    env = await invoke<Envelope<T>>("engine_request", { command, params });
  } catch (e) {
    throw new EngineError("engine_unreachable", String(e), {}, []);
  }
  if (env.status !== "ok" || env.data === undefined) {
    const err = env.error ?? { code: "invalid_response", message: "Respuesta del motor sin datos.", details: {} };
    throw new EngineError(err.code, err.message, err.details, env.warnings ?? []);
  }
  return { data: env.data, warnings: env.warnings };
}

export function asEngineError(e: unknown): EngineError {
  return e instanceof EngineError ? e : new EngineError("ui_error", String(e), {}, []);
}

/** Load data from the engine; never substitutes defaults when the call fails. */
export function useQuery<T>(command: string, params: Record<string, unknown>, deps: unknown[]) {
  const [state, setState] = useState<{ result?: Result<T>; error?: EngineError; loading: boolean }>({ loading: true });
  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true }));
    call<T>(command, params)
      .then((result) => setState({ result, loading: false }))
      .catch((e) => setState({ error: asEngineError(e), loading: false }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(reload, [reload]);
  return { ...state, reload };
}

// --- contract v1 data types ------------------------------------------------------------------------

export type Topology = "on_grid" | "hybrid" | "off_grid";
export type Provenance = "measured" | "documentary" | "estimated" | "unknown";

export type Project = {
  project_id: string;
  name: string;
  client: { name: string; contact: string | null };
  location: {
    address: string | null;
    municipality: string | null;
    province: string | null;
    latitude: number | null;
    longitude: number | null;
  };
  objective: string | null;
  responsible: string | null;
  topology: Topology | null;
  state: string;
  revision: number;
  duplicated_from: string | null;
  archived: boolean;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export type Load = {
  load_id: string;
  name: string;
  power_w: number;
  quantity: number;
  hours_per_day: number;
  utilization_factor: number | null;
  simultaneity_factor: number | null;
  phase: string | null;
  criticality: "critical" | "essential" | "non_critical" | null;
  provenance: Exclude<Provenance, "unknown">;
  notes: string | null;
  operating_windows: { from: string; to: string }[] | null;
};

export type Invoice = {
  invoice_id: string;
  previous_reading_date: string;
  current_reading_date: string;
  days: number;
  energy_kwh: number;
  demand_kw: number | null;
  reading_type: "actual" | "estimated_by_utility" | null;
  tariff_code: string | null;
  charges_total: number | null;
  currency: string | null;
};

export type Quantity = { name: string; value: number | string | boolean; unit: string | null; provenance?: string; ref?: string };

export type Finding = {
  finding_id: string;
  code: string;
  severity: "info" | "warning" | "blocking";
  message: string;
  cause: string;
  evidence_request: boolean;
  details: Record<string, unknown>;
};

export type CalcResult = {
  run_id: string;
  method: { id: string; version: string; description: string };
  engine_version: string;
  input_hash: string;
  inputs: Quantity[];
  outputs: Quantity[];
  sources: string[];
  assumptions: Msg[];
  warnings: Msg[];
  errors: Msg[];
  constraints: string[];
  status: "valid" | "preliminary" | "not_computable";
  created_at: string;
  findings?: Finding[];
  details?: Record<string, unknown>;
};

export type SurveyField = {
  key: string;
  section: string;
  label: string;
  kind: "quantity" | "enum" | "boolean" | "text" | "virtual";
  required: boolean | null;
  required_note: string;
  depends_on: string[];
  status: "recorded" | "missing" | "unknown" | "conflicting";
  value: unknown;
  unit?: string | null;
  options?: string[];
  unit_hint?: string;
  measurement_ids: string[];
  unknown_reasons?: (string | null)[];
};

export type SurveyRequirements = {
  catalog: { id: string; version: string; status: string };
  complete: boolean;
  missing_required: string[];
  unknown_required: string[];
  conflicting: string[];
  indeterminate: string[];
  fields: SurveyField[];
};

export type Evidence = {
  evidence_id: string;
  kind: "photo" | "plan" | "invoice" | "document";
  original_name: string;
  media_type: string;
  size_bytes: number;
  sha256: string;
  description: string | null;
  added_at: string;
  availability: "available" | "missing" | "corrupted";
};

export type MeasurementVersion = {
  version: number;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  measured_at: string | null;
  method: string | null;
  instrument: string | null;
  operator: string | null;
  provenance: Provenance;
  unknown_reason: string | null;
  evidence_id: string | null;
  notes: string | null;
  change_reason: string | null;
  recorded_at: string;
};

export type MeasurementHistory = { measurement_id: string; parameter: string; versions: MeasurementVersion[] };

export type ProfileSummary = {
  profile_id: string;
  name: string;
  timezone: string;
  resolution_minutes: number;
  source_quantity: "power" | "energy";
  source_unit: string;
  timestamp_convention: "interval_start" | "interval_end";
  source_filename: string;
  provenance: string;
  interval_count: number;
  first_interval_start_utc: string;
  last_interval_end_utc: string;
  covered_days: number;
  total_energy_kwh: number;
  average_daily_energy_kwh: number;
  peak_interval_average_power_kw: number;
  gaps: { from: string; to: string; missing_intervals: number }[];
};

/** Native file picker (tauri-plugin-dialog). Returns null when the user cancels. */
export async function pickFile(name: string, extensions: string[]): Promise<string | null> {
  const { open } = await import("@tauri-apps/plugin-dialog");
  const selected = await open({ multiple: false, directory: false, filters: [{ name, extensions }] });
  return typeof selected === "string" ? selected : null;
}
