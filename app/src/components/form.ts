// Form helpers: empty inputs become null (never 0), so the engine can tell "not given" from zero.
import { EngineError } from "../api";

export const textOrNull = (s: string): string | null => (s.trim() === "" ? null : s.trim());

/** Parse a decimal input. Invalid text raises an error shown next to the form (RI-02): it is never
 *  sent as null or 0 (JSON.stringify would silently turn NaN into null). */
export function numberOrNull(s: string, field: string): number | null {
  const t = s.trim();
  if (t === "") return null;
  if (t.includes(",")) {
    throw new EngineError("invalid_number", `«${field}»: use punto como separador decimal.`, { field }, []);
  }
  const n = Number(t);
  if (!Number.isFinite(n)) {
    throw new EngineError("invalid_number", `«${field}» no es un número válido.`, { field, value: t }, []);
  }
  return n;
}

export function requiredNumber(s: string, field: string): number {
  const n = numberOrNull(s, field);
  if (n === null) throw new EngineError("missing_value", `Falta «${field}».`, { field }, []);
  return n;
}

/** Drop keys whose value is null so optional params are simply omitted. */
export function compact(obj: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(obj).filter(([, v]) => v !== null && v !== undefined));
}
