// UI tests with the Tauri bridge mocked. They check the UI's own rules (RI-02, ERS Appendix A):
// engine errors are shown as errors, "not computable" never shows numbers, bad numbers are never sent.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Plain mock bridge (not vi.fn): vitest's spy chains the returned promise without a rejection
// handler, which reports a rejected invoke() as an unhandled error even when call() handles it.
type Impl = (cmd: string, args?: { command: string; params: unknown }) => Promise<unknown>;
const bridge = vi.hoisted(() => ({
  calls: [] as unknown[][],
  impl: (() => Promise.resolve(undefined)) as Impl,
}));
vi.mock("@tauri-apps/api/core", () => ({
  invoke: (cmd: string, args?: { command: string; params: unknown }) => {
    bridge.calls.push([cmd, args]);
    return bridge.impl(cmd, args);
  },
}));
const respond = (impl: Impl) => { bridge.impl = impl; };

import { call, CalcResult, EngineError } from "./api";
import { CalcResultView } from "./components/CalcResultView";
import { numberOrNull } from "./components/form";
import { ProjectList } from "./views/ProjectList";
import { Loads } from "./views/Loads";
import { parseEvents, parseWindows, Simulation } from "./views/Simulation";
import { Economics, parseBlocks, parseCapex, parseReplacements } from "./views/Economics";
import { Alternatives, parseAccessories } from "./views/Alternatives";

const ok = (data: unknown, warnings: unknown[] = []) => ({
  contract_version: "1.0", request_id: "ui-1", engine_version: "0.1.0", status: "ok", data, warnings,
});
const fail = (code: string, message: string, details = {}) => ({
  contract_version: "1.0", request_id: "ui-1", engine_version: "0.1.0", status: "error",
  error: { code, message, details }, warnings: [],
});

const baseResult: CalcResult = {
  run_id: "r", method: { id: "load_inventory_daily_energy", version: "1.0.0", description: "E = P·t" },
  engine_version: "0.1.0", input_hash: "a".repeat(64), inputs: [], outputs: [], sources: ["fuente"],
  assumptions: [], warnings: [], errors: [], constraints: ["límite"], status: "valid", created_at: "2026-11-28T00:00:00Z",
};

beforeEach(() => { bridge.calls = []; bridge.impl = () => Promise.resolve(undefined); });
afterEach(cleanup);

describe("api.call", () => {
  it("returns data and warnings from an ok envelope", async () => {
    respond(() => Promise.resolve(ok({ x: 1 }, [{ code: "w", message: "aviso" }])));
    const res = await call<{ x: number }>("project.list");
    expect(res.data.x).toBe(1);
    expect(res.warnings[0].code).toBe("w");
    expect(bridge.calls).toEqual([["engine_request", { command: "project.list", params: {} }]]);
  });

  it("throws an EngineError for an error envelope instead of returning empty data", async () => {
    respond(() => Promise.resolve(fail("not_found", "El proyecto no existe.")));
    await expect(call("project.get", { project_id: "x" })).rejects.toMatchObject({ code: "not_found" });
  });

  it("reports an unreachable engine as an error", async () => {
    respond(() => Promise.reject("Motor de cálculo no disponible")); // Tauri rejects with a string
    const err = await call("project.list").catch((e) => e);
    expect(err).toBeInstanceOf(EngineError);
    expect(err.code).toBe("engine_unreachable");
  });
});

describe("numberOrNull", () => {
  it("maps empty to null, never to zero", () => expect(numberOrNull("  ", "x")).toBeNull());
  it("parses decimals with a point", () => expect(numberOrNull("1.5", "x")).toBe(1.5));
  it("rejects a decimal comma", () => expect(() => numberOrNull("1,5", "Potencia")).toThrow(/punto/));
  it("rejects text instead of sending NaN (which JSON would turn into null)", () =>
    expect(() => numberOrNull("abc", "Potencia")).toThrow(/no es un número/));
});

describe("CalcResultView", () => {
  it("shows NO CALCULABLE and the cause, with no numbers", () => {
    render(<CalcResultView result={{ ...baseResult, status: "not_computable",
      errors: [{ code: "no_loads", message: "El proyecto no tiene cargas registradas." }] }} />);
    expect(screen.getByText("NO CALCULABLE")).toBeTruthy();
    expect(screen.getByText("El proyecto no tiene cargas registradas.")).toBeTruthy();
    expect(document.querySelector("table.outputs")).toBeNull();
  });

  it("stamps PRELIMINAR and lists assumptions", () => {
    render(<CalcResultView result={{ ...baseResult, status: "preliminary",
      outputs: [{ name: "daily_energy", value: 6, unit: "kWh/d" }],
      assumptions: [{ code: "utilization_factor_assumed", message: "se asume 1" }] }} />);
    expect(screen.getByText("PRELIMINAR")).toBeTruthy();
    expect(screen.getByText("Energía diaria")).toBeTruthy();
    expect(screen.getByText("6 kWh/d")).toBeTruthy();
    expect(screen.getByText(/se asume 1/)).toBeTruthy();
  });

  it("draws 24 hourly bars for the estimated profile", () => {
    const outputs = Array.from({ length: 24 }, (_, h) => ({ name: `hourly_energy_h${String(h).padStart(2, "0")}`, value: h, unit: "kWh" }));
    render(<CalcResultView result={{ ...baseResult, status: "preliminary", outputs }} />);
    expect(document.querySelectorAll(".hourly-bar")).toHaveLength(24);
  });
});

describe("ProjectList", () => {
  it("lists the projects returned by the engine", async () => {
    respond(() => Promise.resolve(ok({ projects: [{
      project_id: "p1", name: "Residencia A", client: { name: "Cliente A", contact: null },
      location: { address: null, municipality: "Santiago", province: null, latitude: null, longitude: null },
      objective: null, responsible: null, topology: "hybrid", state: "draft", revision: 1, duplicated_from: null,
      archived: false, archived_at: null, created_at: "2026-11-28T00:00:00Z", updated_at: "2026-11-28T00:00:00Z",
    }] })));
    render(<ProjectList onOpen={() => {}} />);
    expect(await screen.findByText("Residencia A")).toBeTruthy();
    expect(screen.getByText("Híbrido")).toBeTruthy();
  });

  it("shows the engine error instead of an empty list", async () => {
    respond(() => Promise.resolve(fail("internal_error", "Error interno del motor; no se guardó ningún cambio.")));
    render(<ProjectList onOpen={() => {}} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText(/Todavía no hay proyectos/)).toBeNull();
  });
});

describe("Loads form", () => {
  it("does not send a load whose power is not a number", async () => {
    respond((_, args) =>
      Promise.resolve(args?.command === "load.list" ? ok({ loads: [] })
        : args?.command === "profile.list" ? ok({ profiles: [] }) : ok({})));
    render(<Loads projectId="00000000-0000-4000-8000-000000000000" readOnly={false} />);
    await screen.findByText("Sin cargas registradas.");
    const inputs = document.querySelectorAll("form input");
    fireEvent.change(inputs[0], { target: { value: "Nevera" } });       // name
    fireEvent.change(inputs[1], { target: { value: "ciento cincuenta" } }); // power
    fireEvent.change(inputs[3], { target: { value: "24" } });           // hours
    fireEvent.submit(document.querySelector("form")!);
    expect(await screen.findByText(/«Potencia» no es un número válido/)).toBeTruthy();
    await waitFor(() => expect(bridge.calls.some((c) => (c[1] as { command: string } | undefined)?.command === "load.add")).toBe(false));
  });
});

import { Catalog } from "./views/Catalog";
import { SurfaceSketch } from "./views/Surfaces";

const RULES = {
  version: "0.1.0", status: "draft",
  categories: {
    pv_module: [
      { key: "voc", label: "Voc", kind: "quantity", unit_hint: "V", required: true },
      { key: "temp_coeff_voc", label: "Coef. Voc", kind: "fixed_unit", unit: "%/°C", required: true },
    ],
    inverter: [], battery: [], protection: [],
  },
};

function catalogBridge(equipment: unknown[]) {
  respond((_, args) => Promise.resolve(
    args?.command === "catalog.rules" ? ok(RULES)
      : args?.command === "catalog.list" ? ok({ equipment }) : ok({})));
}

describe("Catalog", () => {
  it("states that the catalog starts empty instead of showing sample data", async () => {
    catalogBridge([]);
    render(<Catalog />);
    expect(await screen.findByText("No hay equipos que mostrar.")).toBeTruthy();
  });

  it("marks incomplete equipment as not selectable", async () => {
    catalogBridge([{ equipment_id: "e1", category: "pv_module", manufacturer: "Fabricante de prueba", model: "M1",
      revision_count: 1, current: { revision: 1, params: {}, source: "prueba", datasheet_sha256: null, change_reason: null,
        recorded_at: "2026-11-30T00:00:00Z", complete: false, missing_required: ["voc"] } }]);
    render(<Catalog />);
    expect(await screen.findByText(/faltan 1; no seleccionable/)).toBeTruthy();
  });

  it("rejects a decimal comma in a datasheet value without calling the engine", async () => {
    catalogBridge([]);
    render(<Catalog />);
    fireEvent.click(await screen.findByText("Agregar equipo"));
    const inputs = document.querySelectorAll("form input");
    fireEvent.change(inputs[0], { target: { value: "Fabricante de prueba" } });
    fireEvent.change(inputs[1], { target: { value: "M1" } });
    fireEvent.change(inputs[2], { target: { value: "52,0" } }); // Voc
    fireEvent.change(document.querySelector("form label.wide input")!, { target: { value: "ficha" } });
    fireEvent.submit(document.querySelector("form")!);
    expect(await screen.findByText(/use punto como separador decimal/)).toBeTruthy();
    expect(bridge.calls.some((c) => (c[1] as { command: string } | undefined)?.command === "catalog.add")).toBe(false);
  });
});

describe("SurfaceSketch", () => {
  it("draws the outline, each exclusion and a scale bar", () => {
    render(<SurfaceSketch s={{ surface_id: "s", name: "Techo", outline: [[0, 0], [10, 0], [10, 8], [0, 8]], tilt_deg: 10,
      azimuth_deg: 180, height_m: null, edge_setback_m: 0, provenance: "measured",
      exclusions: [{ exclusion_id: "x", kind: "obstacle", polygon: [[1, 1], [3, 1], [3, 4], [1, 4]], height_m: null }] }} />);
    expect(document.querySelectorAll("polygon")).toHaveLength(2);
    expect(screen.getByText("10 m")).toBeTruthy();
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("10.00 × 8.00 m");
  });
});

import { Electrical } from "./views/Electrical";

describe("Electrical", () => {
  it("says there is no complete equipment instead of offering made-up options", async () => {
    respond((_, args) => Promise.resolve(args?.command === "catalog.list" ? ok({ equipment: [] }) : ok({})));
    render(<Electrical projectId="00000000-0000-4000-8000-000000000000" />);
    expect((await screen.findAllByText("Sin equipos completos en el catálogo")).length).toBe(4); // inverter, module, inverter, protection
  });

  it("shows each string check with its equation and marks failures", async () => {
    const equipment = [{ equipment_id: "m", manufacturer: "Fabricante de prueba", model: "M", current: { revision: 1 } }];
    const result = { ...baseResult, status: "preliminary", outputs: [{ name: "configuration_valid", value: false, unit: null }],
      details: { valid_series: [4, 9], valid_parallel_per_mppt: [1], checks: [
        { test: "voc_cold_vs_inverter", label: "Voc máxima del string ≤ tensión DC máxima del inversor",
          equation: "10 × 52.0 V × (1 + -0.25/100 × (5 − 25)) = 546.0 V", value: 546, operator: "<=", limit: 500, unit: "V", pass: false },
      ] } };
    respond((_, args) => Promise.resolve(
      args?.command === "catalog.list" ? ok({ equipment }) : args?.command === "calc.string_check" ? ok(result) : ok({})));
    render(<Electrical projectId="00000000-0000-4000-8000-000000000000" />);
    await screen.findAllByText(/Fabricante de prueba M/);
    const stringForm = document.querySelectorAll("form")[1]; // [0] inverter check, [1] strings
    const selects = stringForm.querySelectorAll("select");
    fireEvent.change(selects[0], { target: { value: "m" } });
    fireEvent.change(selects[1], { target: { value: "m" } });
    fireEvent.submit(stringForm);
    expect(await screen.findByText("No cumple")).toBeTruthy();
    expect(screen.getByText(/= 546.0 V/)).toBeTruthy();
    expect(screen.getByText(/Longitudes válidas: 4 a 9/)).toBeTruthy();
  });
});

describe("SurfaceSketch with layout", () => {
  it("draws one polygon per placed module", () => {
    render(<SurfaceSketch s={{ surface_id: "s", name: "Techo", outline: [[0, 0], [4, 0], [4, 2], [0, 2]], tilt_deg: null,
      azimuth_deg: null, height_m: null, edge_setback_m: 0, provenance: "measured", exclusions: [] }}
      modules={[[[0, 0], [1, 0], [1, 2], [0, 2]], [[1, 0], [2, 0], [2, 2], [1, 2]]]} />);
    expect(document.querySelectorAll("polygon.sk-module")).toHaveLength(2);
  });
});

describe("Inverter check", () => {
  it("shows 'review required' distinctly from pass and fail", async () => {
    const equipment = [{ equipment_id: "i", manufacturer: "Fabricante de prueba", model: "I", current: { revision: 1 } }];
    const result = { ...baseResult, status: "preliminary", outputs: [{ name: "compatibility", value: "review_required", unit: null }],
      details: { checks: [
        { test: "frequency", label: "Frecuencia", result: "pass", detail: "60 Hz" },
        { test: "phases", label: "Fases", result: "review", detail: "single_phase en split_phase" },
      ] } };
    respond((_, args) => Promise.resolve(
      args?.command === "catalog.list" ? ok({ equipment }) : args?.command === "calc.inverter_check" ? ok(result) : ok({})));
    render(<Electrical projectId="00000000-0000-4000-8000-000000000000" />);
    await screen.findAllByText(/Fabricante de prueba I/);
    const form = document.querySelectorAll("form")[0];
    fireEvent.change(form.querySelector("select")!, { target: { value: "i" } });
    fireEvent.submit(form);
    expect(await screen.findByText("Requiere revisión")).toBeTruthy();
    expect(screen.getByText("Cumple")).toBeTruthy();
    expect(screen.getByText("Requiere revisión técnica")).toBeTruthy();
  });
});

describe("Simulation", () => {
  const pid = "00000000-0000-4000-8000-000000000000";

  it("draws 12 monthly bars and keeps them out of the outputs table", () => {
    const outputs = [{ name: "annual_ac_energy", value: 9000, unit: "kWh" },
      ...Array.from({ length: 12 }, (_, m) => ({ name: `ac_energy_month_${String(m + 1).padStart(2, "0")}`, value: 700 + m, unit: "kWh" }))];
    render(<CalcResultView result={{ ...baseResult, status: "preliminary", outputs }} />);
    expect(document.querySelectorAll(".hourly-bar")).toHaveLength(12);
    expect(document.querySelectorAll("table.outputs tr")).toHaveLength(1);
    expect(screen.getByText("Energía AC anual")).toBeTruthy();
  });

  it("asks for weather data first and does not import without a declared source", async () => {
    respond((_, args) => Promise.resolve(
      args?.command === "weather.list" ? ok({ datasets: [] }) : args?.command === "catalog.list" ? ok({ equipment: [] }) : ok({})));
    render(<Simulation projectId={pid} readOnly={false} />);
    expect(await screen.findByText("Sin datos meteorológicos importados.")).toBeTruthy();
    expect(screen.getByText("Importe primero un archivo meteorológico")).toBeTruthy();
    fireEvent.click(screen.getByText("Elegir archivo e importar"));
    expect(await screen.findByText(/Indique la fuente de los datos meteorológicos/)).toBeTruthy();
    expect(bridge.calls.some(([, a]) => (a as { command: string }).command === "weather.import")).toBe(false);
  });

  it("does not simulate without a declared albedo (no default is invented)", async () => {
    const datasets = [{ weather_id: "w", name: "TMY prueba", file_format: "epw", kind: "typical_year", source_description: "Prueba",
      latitude_deg: 18.47, longitude_deg: -69.9, elevation_m: 14, utc_offset_hours: -4, timezone: null, interval_count: 8760,
      first_interval_start_utc: "a", last_interval_end_utc: "b", ghi_insolation_kwh_m2: 2000, temp_air_mean_c: 27,
      source_filename: "p.epw", source_sha256: "f".repeat(64), provenance: "documentary" }];
    respond((_, args) => Promise.resolve(
      args?.command === "weather.list" ? ok({ datasets }) : args?.command === "catalog.list" ? ok({ equipment: [] }) : ok({})));
    render(<Simulation projectId={pid} readOnly={false} />);
    await screen.findByText("TMY prueba");
    const form = document.querySelector("form")!;
    fireEvent.change(screen.getByLabelText("Número de módulos"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Inclinación (°)"), { target: { value: "15" } });
    fireEvent.submit(form);
    expect(await screen.findByText(/Falta «Albedo»/)).toBeTruthy();
    expect(bridge.calls.some(([, a]) => (a as { command: string }).command === "calc.pv_simulation")).toBe(false);
  });
});

describe("Energy balance", () => {
  it("parses outage windows and events, and rejects ambiguous text instead of guessing", () => {
    expect(parseWindows("18:00-22:00; 06:00 - 08:00")).toEqual([{ from: "18:00", to: "22:00" }, { from: "06:00", to: "08:00" }]);
    expect(parseWindows("  ")).toEqual([]);
    expect(() => parseWindows("de 6 a 8")).toThrow(/no válida/);
    expect(parseEvents("2023-06-01T08:00 2023-06-01T12:00\n")).toEqual([{ start: "2023-06-01T08:00", end: "2023-06-01T12:00" }]);
    expect(() => parseEvents("2023-06-01T08:00")).toThrow(/no válido/);
  });

  it("asks for a PV simulation and a load profile before balancing", async () => {
    respond((_, args) => Promise.resolve(
      args?.command === "weather.list" ? ok({ datasets: [] }) : args?.command === "calc.list_runs" ? ok({ runs: [] })
        : args?.command === "profile.list" ? ok({ profiles: [] })
        : ok({ equipment: [{ equipment_id: "b", manufacturer: "Fabricante de prueba", model: "B", current: { revision: 1 } }] })));
    render(<Simulation projectId="00000000-0000-4000-8000-000000000000" readOnly={false} />);
    expect(await screen.findByText("Simule primero la producción FV")).toBeTruthy();
    expect(screen.getByText("Calcule un perfil estimado o importe uno medido (pestaña Cargas)")).toBeTruthy();
    expect(screen.getByText("Ninguno")).toBeTruthy();   // battery is optional, no made-up default
  });
});

describe("Economics", () => {
  it("parses investment, replacements and tariff blocks, rejecting what it cannot read", () => {
    expect(parseCapex("Módulos; 1000.5; cotización A\nMano de obra; 200")).toEqual([
      { description: "Módulos", amount: 1000.5, source: "cotización A" }, { description: "Mano de obra", amount: 200 }]);
    expect(() => parseCapex("")).toThrow(/al menos una partida/);
    expect(() => parseCapex("Módulos; 1,5")).toThrow(/punto/);
    expect(parseReplacements("12; 60000; Inversor")).toEqual([{ year: 12, amount: 60000, description: "Inversor" }]);
    expect(parseBlocks("200 5\n300 10\nresto 20")).toEqual([
      { up_to_kwh: 200, price_per_kwh: 5 }, { up_to_kwh: 300, price_per_kwh: 10 }, { up_to_kwh: null, price_per_kwh: 20 }]);
    expect(() => parseBlocks("200 5\n300 10")).toThrow(/resto/);
  });

  it("offers no example tariff and warns that savings need the official one", async () => {
    respond((_, args) => Promise.resolve(args?.command === "calc.list_runs" ? ok({ runs: [] }) : ok({})));
    render(<Economics projectId="00000000-0000-4000-8000-000000000000" />);
    expect(await screen.findByText("Calcule primero el balance (pestaña Simulación)")).toBeTruthy();
    expect(screen.getByText(/Sin tarifa no se calcula el ahorro monetario/)).toBeTruthy();
  });

  it("shows the cash-flow table of a result", async () => {
    const result = { ...baseResult, method: { ...baseResult.method, id: "economic_evaluation" }, status: "preliminary",
      outputs: [{ name: "simple_payback", value: 5, unit: "años" }],
      details: { currency: "DOP", monthly_year1: [], sensitivity: [{ variable: "capex", change_percent: 20, npv: -1, simple_payback: 6 }],
        cash_flows: [{ year: 0, savings: 0, cash_flow: -100000, cumulative: -100000, discounted: -100000 },
                     { year: 1, savings: 20000, cash_flow: 20000, cumulative: -80000, discounted: 18181.82 }] } };
    respond((_, args) => Promise.resolve(args?.command === "calc.list_runs" ? ok({ runs: [] })
      : args?.command === "calc.economics" ? ok(result) : ok({})));
    render(<Economics projectId="00000000-0000-4000-8000-000000000000" />);
    fireEvent.change(screen.getByLabelText("Horizonte (años)"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Tasa de descuento (%/año)"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText(/Inversión: una partida/), { target: { value: "Sistema; 100000" } });
    fireEvent.submit(document.querySelector("form")!);
    expect(await screen.findByText("Flujo de caja (DOP)")).toBeTruthy();
    expect(screen.getAllByText("Retorno simple")).toHaveLength(2);   // result row and sensitivity header
    expect(screen.getByText("+20 %")).toBeTruthy();
  });
});

describe("Alternatives", () => {
  const pid = "00000000-0000-4000-8000-000000000000";

  it("parses explicit and pending accessories", () => {
    expect(parseAccessories("Cable; 50; m; 120; cotización A\nEstructura; 1; lote; pendiente")).toEqual([
      { description: "Cable", quantity: 50, unit: "m", status: "explicit", unit_cost: 120, cost_source: "cotización A" },
      { description: "Estructura", quantity: 1, unit: "lote", status: "pending" }]);
    expect(() => parseAccessories("Cable; 50")).toThrow(/no válido/);
  });

  it("marks infeasible alternatives and does not let them be recommended", async () => {
    const config = { currency: "DOP", module_id: "m", module_count: 19, inverter_id: "i", inverter_count: 1 };
    const alternatives = [{ alternative_id: "a", name: "C 19 módulos", config, recommended: false, updated_at: "x" },
                          { alternative_id: "b", name: "A 16 módulos", config: { ...config, module_count: 16 }, recommended: false, updated_at: "x" }];
    const evaluation = (id: string, name: string, feasibility: string, issues: unknown[]) => ({
      alternative_id: id, name, recommended: false, currency: "DOP", feasibility, issues, bom: [],
      metrics: { cost_complete: false, known_cost: 0, dc_power_kwp: 9.28 } });
    const comparison = { ...baseResult, method: { ...baseResult.method, id: "alternatives_comparison" }, status: "preliminary",
      outputs: [{ name: "infeasible_count", value: 1, unit: null }],
      details: { alternatives: [
        evaluation("a", "C 19 módulos", "infeasible", [{ severity: "blocking", code: "no_string_arrangement", message: "19 módulos no se reparten en strings iguales válidos" }]),
        evaluation("b", "A 16 módulos", "feasible", []) ] } };
    respond((_, args) => Promise.resolve(
      args?.command === "alternative.list" ? ok({ alternatives }) : args?.command === "calc.alternatives" ? ok(comparison) : ok({ equipment: [] })));
    render(<Alternatives projectId={pid} readOnly={false} />);
    fireEvent.click(await screen.findByText("Comparar alternativas"));
    expect(await screen.findByText("Inviable")).toBeTruthy();
    expect(screen.getByText(/no se reparten en strings/)).toBeTruthy();
    const buttons = screen.getAllByText("Recomendar") as HTMLButtonElement[];
    expect(buttons.map((b) => b.disabled)).toEqual([true, false]);
  });
});
