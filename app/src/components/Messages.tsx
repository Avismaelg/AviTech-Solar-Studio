import { EngineError, Msg } from "../api";

type Violation = { path: string; keyword: string; detail: string };
type RowError = { line: number; code: string; message: string };

/** An engine error is always shown as an error, with its cause, next to the action (RI-02). */
export function ErrorBox({ error }: { error?: EngineError }) {
  if (!error) return null;
  const violations = (error.details.violations as Violation[] | undefined) ?? [];
  const rows = (error.details.rows as RowError[] | undefined) ?? [];
  return (
    <div className="msg msg-error" role="alert">
      <strong>{error.message}</strong> <code>{error.code}</code>
      {violations.length > 0 && (
        <ul>
          {violations.map((v, i) => (
            <li key={i}>
              <code>{v.path}</code>: {v.detail}
            </li>
          ))}
        </ul>
      )}
      {rows.length > 0 && (
        <ul>
          {rows.map((r, i) => (
            <li key={i}>
              Línea {r.line}: {r.message}
            </li>
          ))}
        </ul>
      )}
      <Warnings items={error.warnings} />
    </div>
  );
}

export function Warnings({ items, title }: { items?: Msg[]; title?: string }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="msg msg-warning">
      {title && <strong>{title}</strong>}
      <ul>
        {items.map((w, i) => (
          <li key={i}>
            {w.message} <code>{w.code}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}
