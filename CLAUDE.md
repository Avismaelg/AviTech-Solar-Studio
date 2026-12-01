# CLAUDE.md — AviTech Solar Engineering Studio (ASES)

Aplicación de escritorio (Windows 11 x64, local, offline) para convertir un levantamiento técnico de campo en un proyecto fotovoltaico verificable: diagnóstico, dimensionamiento, simulación horaria, evaluación económica e informes.

## Lectura obligatoria antes de actuar

1. `docs/requisitos/ERS.md` — especificación (Rev. 0.1, borrador). Fuente de verdad: `ERS_AviTech_Solar_Engineering_Studio.docx`.
2. `docs/sprint-0/AUDITORIA-ENTORNO.md` — qué hay instalado y qué falta.
3. `docs/arquitectura/adr/` — decisiones de arquitectura (las `Propuesta` no están aprobadas).
4. `docs/qa/MATRIZ-RF-PRUEBAS.md` — trazabilidad RF → prueba.

## Estado

Etapa 1 (2026-11-28/29) completa en motor (`engine/`) y UI (`app/`): contrato JSON v1, SQLite con migraciones, RF-01 a RF-06 (RF-02 con catálogo de levantamiento `engine/src/ases_engine/rules/survey_catalog.json` en borrador; RF-06 sin umbrales normativos; RF-05 con perfil medido CSV y perfil estimado de día tipo), evidencias, importaciones CSV e historial de mediciones. RNF-08 (20 interrupciones) y RNF-11 (cobertura ≥ 90 %) verificados; instalador NSIS generado (RNF-13, falta prueba en Windows limpio). ADR-0001 y ADR-0002 aprobadas.

Etapa 2 (2026-11-30), motor + UI: RF-07 superficies y área neta (croquis a escala), RF-08 catálogo con revisiones (vacío: se carga solo desde fichas reales; reglas en `rules/equipment_params.json`, borrador), RF-09 distribución de módulos (cuadrícula, coordenadas en `details`), RF-10 potencia FV, RF-11 strings (ecuación por prueba, sin márgenes normativos), RF-13 caída de tensión DC/AC monofásica y RF-15 energía de baterías. RF-12 y RF-14 solo con comprobaciones de ficha y levantamiento (pass / fail / review); nunca aprueban. Pendiente de reglas revisadas: interconexión RD, márgenes y factores normativos, SPD, corriente inversa, puesta a tierra, trifásica y ampacidad de RF-13.

Etapa 3 (2026-11-30), motor + UI: RF-16 importación meteorológica (EPW o CSV horario documentado; año típico de 8760 h o serie histórica contigua; nada se rellena) y simulación horaria con pvlib (SPA, Perez, SAPM, PVWatts DC e inversor) en motor y UI. El albedo y las pérdidas los declara el usuario con su fuente; sin sombreado. El catálogo (reglas v0.2.0) añade la eficiencia del inversor. RF-17 balance horario con batería, red y apagones declarados (despacho de autoconsumo; la batería no se carga de la red; conservación de energía y límites de SOC verificados en cada hora); usa ejecuciones previas de simulación FV y de perfil de carga (`calc.list_runs`). RF-18 evaluación económica (flujo anual, VAN, TIR, retorno simple y descontado, sensibilidad) con ahorro por tarifa de bloques sobre el balance o ahorro declarado; sin tarifa no hay ahorro monetario; tarifas, exportación y degradación siempre declaradas con fuente (no hay tarifas incorporadas; medición neta `[PENDIENTE]`). RF-19 alternativas (hasta 10 por proyecto) con lista de materiales derivada, costos con fuente y factibilidad tomada de las comprobaciones vigentes de RF-09, RF-11 y RF-12 (inviable / no verificada / factible); solo una alternativa factible puede marcarse como recomendada y la marca se retira al cambiarla.

## Reglas no negociables (ERS + instrucciones de ejecución)

1. No inventar resultados de pruebas, datos, fórmulas, normas, tarifas ni fichas de equipo. Todo vacío se marca `[PENDIENTE]`.
2. Prohibidos: botones sin acción, datos ficticios presentados como producción, fórmulas sin fuente, afirmaciones de cumplimiento normativo sin revisión humana.
3. Un error nunca se representa como cero ni como resultado exitoso (contrato de resultado, Apéndice A).
4. Todo dato lleva procedencia: medido, documental, estimado o desconocido.
5. El software no aprueba diseños eléctricos ni estructurales; los entregables con bloqueos llevan sello PRELIMINAR / NO VALIDADO.
6. Implementar una etapa vertical a la vez (Apéndice C); ejecutar pruebas y registrar comandos y resultados antes de declarar terminado.
7. No instalar dependencias ni toolchains sin justificación y aprobación del usuario.
8. No guardar secretos en el repo. Pedir confirmación antes de acciones destructivas o cambios de alcance.
9. Español para documentación e interfaz; inglés para código, tablas y esquemas JSON.

## Stack (ADR-0001, aprobado)

- Escritorio: Tauri 2 (Rust) + React + TypeScript.
- Motor de ingeniería: Python 3.12 (pvlib, NumPy, SciPy, Pandas, Pint, Shapely), empaquetado dentro del instalador.
- Persistencia: SQLite con migraciones + archivos de evidencia con checksum.
- Contrato UI↔motor: JSON versionado (RI-04).

## Comandos

Motor (desde la raíz del repo; venv del proyecto en `.venv`, Python 3.12.10):

- Pruebas: `cd engine; ..\.venv\Scripts\python.exe -m pytest -q` (incluye el ensayo RNF-08 de 20 interrupciones, unos 30 s)
- Cobertura de ramas con umbral del 90 % (RNF-11, también en CI): `cd engine; ..\.venv\Scripts\python.exe -m pytest -q --cov`
- Motor empaquetado (RNF-13, PyInstaller *onedir* + prueba de humo): `.venv\Scripts\python.exe engine\packaging\build_engine.py` → `app/src-tauri/engine-dist/ases-engine/`. Dependencias de construcción: `engine/requirements-build.lock`
- *Sidecar* manual: `$env:PYTHONPATH="engine\src"; .venv\Scripts\python.exe -m ases_engine --workspace <carpeta>` (una petición JSON por línea en stdin)
- Dependencias fijadas: `engine/requirements.lock` (instalar con `pip install -r`)
- Contrato v1: `engine/src/ases_engine/contracts/v1/*.schema.json`; migraciones: `engine/src/ases_engine/migrations/NNNN_*.sql` (nunca editar una ya publicada; añadir otra)

Shell de escritorio (`app/`, Tauri 2 + React 19 + TypeScript + Vite). Rust está en `%USERPROFILE%\.cargo\bin` (rustc 1.100.1, toolchain MSVC), que no está en el PATH de Git Bash; compilar con `CARGO_BUILD_JOBS=2` por la RAM.

- Dependencias: `cd app; npm install`
- Comprobar tipos y compilar la UI: `cd app; npm run build`
- Pruebas de UI (Vitest, puente Tauri simulado): `cd app; npm test`
- Instalador Windows (NSIS por usuario, sin administrador): `cd app; npm run build:installer` (empaqueta el motor y luego `tauri build --config src-tauri/tauri.release.conf.json`). El crate `tauri` y `@tauri-apps/api` deben compartir versión menor (hoy 2.12). Salida: `app/src-tauri/target/release/bundle/nsis/*-setup.exe` (25,5 MiB). Con poca RAM libre, el enlazado con LTO se queda sin memoria: compilar con `CARGO_BUILD_JOBS=1`, `CARGO_PROFILE_RELEASE_LTO=false` y `CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16` (así se generó el instalador del 2026-11-29)
- Pruebas del puente Rust↔motor (lanzan el motor real): `cd app\src-tauri; cargo test`
- Ejecutar en desarrollo: `cd app; npm run tauri dev`. En compilaciones de depuración el shell usa `.venv` y `engine/src` del repositorio; en *release* exige `ASES_ENGINE_PYTHON`/`ASES_ENGINE_SRC` hasta que exista el motor empaquetado (RNF-13, `[PENDIENTE]`).
- Datos locales de la app: carpeta de datos de Tauri (`%APPDATA%\com.avitech.ases\workspace`).
