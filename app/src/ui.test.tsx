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
