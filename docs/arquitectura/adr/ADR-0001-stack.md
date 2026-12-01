# ADR-0001 — Stack de la aplicación

- Estado: **Aprobada** — 2026-11-28 (por el responsable del producto en sesión de trabajo; registrado a petición suya)
- Fecha: 2026-11-28
- Fuente: ERS §2.1, §2.4, RI-04, RNF-09, RNF-13, RNF-14

## Contexto

La ERS exige una aplicación de escritorio para Windows 11 x64 que funcione sin conexión, con un motor de cálculo determinista y reproducible, y un instalador autónomo que no pida instalar Python a mano. El núcleo de cálculo debe ser portable (pruebas en Windows y Linux).

## Decisión propuesta

| Capa | Tecnología | Motivo |
|---|---|---|
| Shell de escritorio | Tauri 2 (Rust) | Instalador pequeño, usa WebView2; lo propone la ERS §2.4 |
| Interfaz | React + TypeScript + Vite | Lo propone la ERS; el equipo ya domina TS/React |
| Motor | Python 3.12 como proceso *sidecar* empaquetado (PyInstaller o equivalente) | pvlib solo existe en Python; el *sidecar* cumple RNF-13 sin Python del sistema |
| Contrato | JSON versionado sobre stdin/stdout, validado con JSON Schema en ambos lados | RI-04; aísla la UI del motor y permite probar el motor solo |
| Persistencia | SQLite (migraciones versionadas) + carpeta de evidencias con SHA-256 | RF-03, RNF-05, RNF-06, RNF-08 |
| Unidades | Pint en el motor; la UI solo muestra y convierte | Evita errores de unidades (RI-02) |
| Geometría | Shapely (MVP 2D); Three.js en fase 2 | RF-07, RF-09, RF-22 |

## Alternativas consideradas

- **Electron**: más simple de configurar (no requiere Rust), pero el instalador ocupa más de 100 MB y la aplicación consume más RAM, un punto delicado en un equipo de 8 GB. Sigue siendo una alternativa válida si no se aprueba instalar Rust y MSVC Build Tools.
- **Motor en Rust o TS**: descartado; habría que reimplementar los modelos de pvlib, y RF-16 exige compararse con pvlib/SAM.

## Consecuencias

- Requiere instalar Rust y Visual Studio Build Tools (ver `docs/sprint-0/AUDITORIA-ENTORNO.md`).
- Empaquetar el *sidecar* de Python: medido el 2026-11-29 con PyInstaller *onedir*. El motor ocupa 80,7 MB en disco (unos 48 MB son NumPy y bibliotecas de SciPy, arrastradas como dependencias aunque el motor aún no las usa). Instalador NSIS completo: 25,5 MiB comprimido; 81,6 MB instalado. El tamaño crecerá cuando el motor importe pvlib (etapas 2–3). Medido de nuevo el 2026-11-30, ya con pvlib (Etapa 3): 163,6 MB en disco (SciPy, pandas y h5py los arrastra pvlib). pandas y pvlib se importan solo al usar los comandos meteorológicos y de simulación: el motor empaquetado responde a la primera orden en 1,3–2,0 s en caliente; el primer arranque tras construir tardó 8 s (análisis antivirus de los archivos nuevos). La prueba de humo del paquete ejecuta una simulación completa.
- El motor se desarrolla y prueba primero de forma independiente (pytest), sin depender del shell.

## Pendiente

- Licencias de dependencias y datos (RO-02).
