# Shell de escritorio de ASES

Tauri 2 (Rust) + React 19 + TypeScript + Vite. El shell no contiene reglas de dominio: lanza el motor Python (`engine/`) y le reenvía cada petición por JSON Lines (ADR-0002, `src-tauri/src/engine.rs`).

Comandos: ver la sección «Comandos» de `CLAUDE.md` en la raíz del repositorio.

Pendiente: motor empaquetado para *release* (RNF-13), diálogo de archivos para evidencias e importaciones CSV, tipos TypeScript generados desde los esquemas del contrato v1 y pruebas E2E de la interfaz.
