# ADR-0002 — El motor es dueño de la persistencia y del contrato

- Estado: **Aprobada** — 2026-11-28 (por el responsable del producto en sesión de trabajo; registrado a petición suya)
- Fecha: 2026-11-28
- Fuente: ERS RI-04, RF-01, RF-03, RNF-05, RNF-07, RNF-08, RNF-12, RNF-14; ADR-0001

## Contexto

ADR-0001 fija Tauri + React y un motor Python *sidecar*, pero no dice quién escribe en SQLite. Si la UI (vía Rust) y el motor escribieran por separado, las reglas de validación, procedencia y auditoría se duplicarían en dos lenguajes.

## Decisión propuesta

1. El motor Python (`engine/src/ases_engine`) es el **único** que abre la base SQLite y la carpeta de evidencias del espacio de trabajo.
2. El shell Rust solo lanza el *sidecar* y reenvía mensajes; no contiene reglas de dominio.
3. El transporte es **JSON Lines** por stdin/stdout: una petición por línea, una respuesta por línea. stderr se reserva para el registro técnico (sin datos de cliente ni credenciales, RNF-04).
4. Los esquemas del contrato v1 viven en `engine/src/ases_engine/contracts/v1/` (JSON Schema 2020-12). La UI los consumirá desde ahí (tipos TS generados) para que exista una única fuente.
5. Toda orden se ejecuta en una transacción `BEGIN IMMEDIATE`; si falla, se deshace completa (RNF-08).
6. Las migraciones son archivos SQL numerados; antes de migrar una base existente se crea una copia con la API de respaldo de SQLite (RNF-12).
7. Las evidencias se guardan direccionadas por contenido (`evidence/<sha[0:2]>/<sha256>.<ext>`). Así, duplicar un proyecto no copia archivos y la integridad se verifica recalculando el hash (RF-03, RNF-05).

## Alternativas consideradas

- **Persistencia en Rust (`tauri-plugin-sql`)**: deja la UI más cerca de los datos, pero duplica las validaciones y obliga a probar las reglas en dos lenguajes.
- **Servidor HTTP local en el motor**: abre un puerto local, lo que aumenta la superficie de ataque, y no aporta nada frente a stdin/stdout en una aplicación monousuario.

## Consecuencias

- El motor se puede probar completo con pytest, sin UI (RNF-14).
- Solo hay un proceso escritor, así que no hay concurrencia entre escritores.
- La latencia de cada orden incluye serializar el JSON; RNF-01 (P95 ≤ 300 ms) se medirá cuando exista la UI. `[PENDIENTE]`
