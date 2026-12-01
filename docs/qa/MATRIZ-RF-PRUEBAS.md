# Matriz de trazabilidad RF → pruebas

Fuente: ERS Apéndice B y criterios de aceptación de §3.2. Columna «Prueba automatizada»: ruta del test cuando exista; `—` si todavía no existe. Estado a 2026-11-30: motor con 261 pruebas en verde (`engine/tests/`), shell con 24 pruebas de UI (`app/src/ui.test.tsx`, Vitest) y 5 del puente Rust (`app/src-tauri/src/engine.rs`); CI verde en Windows y Linux (motor) y Windows (shell). RF-01 a RF-15 implementados en motor e interfaz (Etapas 1 y 2) y RF-16 (Etapa 3); faltan pruebas E2E de la interfaz con la app real.

| RF | Nombre | Etapa | Caso | Criterio verificable (de la ERS) | Prueba automatizada | Estado |
|---|---|---|---|---|---|---|
| RF-01 | Expediente y versiones | 1 | CP-01 | Dos proyectos persisten separados tras reabrir; duplicar da nuevo UUID | `engine/tests/test_projects.py` (CP-01 con reapertura, duplicado, archivo, búsqueda, auditoría, revisión aprobada inmutable) | Parcial — motor y UI; falta E2E |
| RF-02 | Levantamiento adaptativo | 1 | CP-01 | Híbrido con generador exige transferencia y cargas críticas; on-grid sin respaldo no exige batería | `engine/tests/test_survey.py` (híbrido con generador exige transferencia y cargas críticas; on-grid sin respaldo no exige batería; lógica de tres estados; validación por catálogo) | Parcial — catálogo `draft` sin revisión `[PENDIENTE]`; falta UI |
| RF-03 | Evidencia y procedencia | 1 | CP-01 | Editar medición conserva valor previo; evidencia inaccesible genera alerta | `engine/tests/test_evidence_measurements.py` (historial, evidencia borrada o alterada, tipos de archivo, procedencia) | Parcial — motor y UI; falta E2E |
| RF-04 | Facturación | 1 | CP-02 | Facturas del mismo período no se suman; meses ausentes se informan | `engine/tests/test_invoices.py` (mismo período rechazado y no sumado, huecos informados sin rellenar, días reales, solapes → no calculable, CSV todo o nada) | Parcial — motor y UI; falta E2E |
| RF-05 | Cargas y perfiles | 1 | CP-02 | 2 cargas × 1 kW × 3 h = 6 kWh; el perfil integra el total | `engine/tests/test_loads.py`, `engine/tests/test_profiles.py` (6 kWh; perfil de día tipo que integra el total; CSV con zona horaria, resolución, unidad y convención; huecos sin rellenar; cambio de horario) | Parcial — motor y UI; falta E2E |
| RF-06 | Diagnóstico | 1 | — | Tierra sin verificar bloquea la aprobación; diferencia entre fases pide revisión | `engine/tests/test_diagnosis.py` (tierra sin verificar bloquea, diferencia entre fases → solicitud de revisión, lectura aislada, corriente > interruptor) | Parcial — sin umbrales normativos `[PENDIENTE]`; falta UI |
| RF-07 | Geometría de techo | 2 | CP-03 | 10×8 m − 2×3 m = 74 m²; solapes no se restan dos veces | `engine/tests/test_stage2.py` (10×8 − 2×3 = 74 m²; exclusiones solapadas una sola vez; recorte; distancia a bordes; polígonos inválidos) | Parcial — motor y UI; falta E2E |
| RF-08 | Catálogo trazable | 2 | CP-05 | Equipo sin Voc o sin rango MPPT queda fuera de la selección; editar crea revisión | `engine/tests/test_stage2.py` (sin Voc o sin rango MPPT no es seleccionable; editar crea revisión inmutable; unidades y tipos validados; catálogo vacío de origen) | Parcial — motor; catálogo vacío hasta cargar fichas reales `[PENDIENTE]` |
| RF-09 | Distribución de módulos | 2 | CP-03 | Ningún módulo invade obstáculos ni bordes | `engine/tests/test_stage2b.py` (40 módulos 2×1 en 10×8; ningún módulo invade obstáculos ni se solapa; área suficiente ≠ caben; cambiar modelo recalcula; ficha incompleta no se distribuye) | Parcial — motor y UI; heurística de cuadrícula, sin sombras; falta E2E |
| RF-10 | Potencia FV | 2 | CP-04 | 20 kWh/d, 5 HSP, PR 0,8 → 5 kWp → 9 × 580 W = 5,22 kWp; HSP o PR = 0 se rechazan | `engine/tests/test_stage2.py` (20 kWh/d, 5 HSP, PR 0,8 → 5 kWp, 9 × 580 W = 5,22 kWp; HSP o PR nulos no calculables) | Parcial — motor y UI; falta comprobar espacio (RF-09) |
| RF-11 | Strings | 2 | CP-05 | Voc corregida > límite se rechaza; sin temperatura no se valida | `engine/tests/test_stage2b.py` (Voc a 5 °C = 54,6 V; series válidas 4–9 y 1 por MPPT calculadas a mano; string de 10 rechazado con su ecuación; sin temperatura o límite no se valida) | Parcial — motor y UI; sin márgenes normativos `[PENDIENTE]`; falta E2E |
| RF-12 | Inversor y topología | 2 | CP-05 | Inversor incompatible excluido; sin solución, se explica la causa | `engine/tests/test_stage2c.py` (frecuencia, fases, tipo frente a topología, exportación y potencia DC; incompatible se excluye sin sustituto; monofásico en fase partida pide revisión; sin datos de acometida no se valida) | Parcial — motor y UI; reglas de interconexión RD `[PENDIENTE]` |
| RF-13 | Conductores | 2 | CP-05 | DC 20 m, 10 A, Cu, 4 mm² → 1,75 V; sin método de instalación no se valida la ampacidad | `engine/tests/test_stage2b.py` (DC 20 m, 10 A, ρ 0,0175, 4 mm² → 1,75 V; sin método de instalación no se valida ampacidad) | Parcial — motor y UI; trifásica y tablas de ampacidad `[PENDIENTE]` |
| RF-14 | Protecciones | 2 | CP-05 | Fusible con Vdc insuficiente o poder de corte < falla se rechaza | `engine/tests/test_stage2c.py` (tensión DC insuficiente o capacidad de interrupción menor que la falla se rechaza; dispositivo AC en DC; sin corriente de falla o su fuente no se valida) | Parcial — motor y UI; SPD, corriente inversa, puesta a tierra y factores normativos `[PENDIENTE]` |
| RF-15 | Baterías | 2 | CP-06 | 1 kW × 4 h, DoD 0,8, η 0,9 → 5,56 kWh | `engine/tests/test_stage2.py` (1 kW × 4 h, DoD 0,8, η 0,9 → 5,56 kWh; desde cargas críticas; entradas inválidas no calculables) | Parcial — motor y UI; falta compatibilidad con catálogo |
| RF-16 | Simulación horaria | 3 | CP-07 | TMY incompleto se rechaza; FV nocturna = 0; anual = suma horaria | `engine/tests/test_stage3.py` (EPW y CSV; año típico con 8759 h o sin la primera hora rechazado; marcadores de dato faltante del EPW rechazados, no rellenados; huecos y duplicados rechazados; serie histórica conserva el 29 de febrero; FV nocturna = 0; energía anual = suma de las 8760 h y = suma mensual; misma energía anual que `pvlib.modelchain.ModelChain` con entradas equivalentes, tolerancia 0,5 %; recorte AC; inversor sin eficiencia no simulable) | Parcial — motor y UI; sin sombreado; datos meteorológicos reales los aporta el usuario; comparación con SAM `[PENDIENTE]` |
| RF-17 | Balance y apagones | 3 | CP-07 | Se conserva la energía por intervalo; límites de SOC; energía no servida | — | Pendiente |
| RF-18 | Economía | 3 | CP-08 | 100.000 / 20.000 al año → retorno de 5 años; tarifa desconocida bloquea el ahorro | — | Pendiente |
| RF-19 | Alternativas y BOM | 3 | CP-08 | Cambiar el número de módulos actualiza BOM, potencia y costo | — | Pendiente |
| RF-20 | Informe PDF | 4 | CP-09 | Sello PRELIMINAR si hay bloqueos; no aprueba sin revisión humana | — | Pendiente |
| RF-21 | Trazabilidad | 4 | CP-09 | Cambiar Voc invalida strings y entregables dependientes | — | Pendiente |
| RF-22 | 3D y sombras | 5 | CP-12 | Sombra analítica reproducida dentro de tolerancia `[PENDIENTE]` | — | Fase 2 |
| RF-23 | Optimización | 5 | CP-12 | Óptimo enumerado coincide con el conjunto factible | — | Fase 2 |
| RF-24 | Extracción / IA | 5 | CP-12 | Documento ambiguo no se valida; sin IA, el MVP sigue intacto | — | Fase 2 |

## Nota sobre la ERS

- RF-13: con ρ = 0,0175 Ω·mm²/m, L = 2 × 20 m, I = 10 A y S = 4 mm², ΔV = 0,0175 × 40 × 10 / 4 = **1,75 V**. Coincide con la ERS.
- RF-15: 1 × 4 / (0,8 × 0,9) = **5,56 kWh**. Coincide.
- RF-10: 20 / (5 × 0,8) = 5 kWp; 5000 / 580 = 8,62 → **9 módulos** = 5,22 kWp. Coincide.
- RF-07: 80 − 6 = **74 m²**. Coincide.
- RF-16: no hay caso numérico en la ERS. Se verifica contra una implementación independiente (`ModelChain` de pvlib 0.16.1) con un año sintético de cielo despejado (Ineichen) en 18,47° N, 69,90° O: 5,8 kWp, 15°, azimut 180°, 10 % de pérdidas → 10 957 kWh/año (1889 kWh/kWp, PR 0,77). Son DATOS DE PRUEBA: un cielo siempre despejado sobreestima la producción real.

## Requisitos transversales cubiertos por pruebas del motor

| Requisito | Prueba | Alcance |
|---|---|---|
| RI-04 | `engine/tests/test_contract.py` | Versión, campos, orden desconocida, tipos, JSON inválido y NaN rechazados; *sidecar* JSON Lines de extremo a extremo |
| RNF-05 | `engine/tests/test_evidence_measurements.py` | Tipo por contenido, extensión distinta del contenido, vacío, tamaño, ruta relativa; SHA-256; SQL parametrizado |
| RNF-07 | `engine/tests/test_loads.py::test_runs_are_persisted_and_reproducible` | Mismo hash de entradas y mismos resultados |
| RNF-08 | `engine/tests/test_rnf08_interruptions.py`, `test_migrations.py`, `test_projects.py::test_failed_command_leaves_no_partial_writes` | Ensayo de 20 interrupciones abruptas del proceso real (árbol de procesos terminado a mitad de ráfaga): 20/20 rondas cortadas con escrituras pendientes, 2696 escrituras confirmadas presentes, duplicados todo-o-nada, `integrity_check` = ok (Windows, 2026-11-28) |
| RNF-12 | `engine/tests/test_migrations.py` | Copia previa a migrar, migración fallida revertida, base más nueva rechazada |
| RNF-13 | `engine/packaging/build_engine.py` (prueba de humo del motor empaquetado), `app/src-tauri/src/engine.rs::packaged_engine_is_used_when_bundled` | Instalador NSIS por usuario generado (25,5 MiB). Ensayo manual el 2026-11-29 en la máquina de desarrollo: instalación silenciosa sin administrador, la app lanza el motor empaquetado como proceso hijo, crea la base en `%APPDATA%`, el motor termina al cerrar la app, desinstalación limpia. `[PENDIENTE]` prueba en Windows limpio con usuario estándar y sin Python |
| RNF-14 | `.github/workflows/engine.yml`, `.github/workflows/app.yml` | Motor en Windows y Linux; shell (UI, compilación y puente Rust) en Windows. En verde en GitHub Actions |
| RNF-11 | `engine/pyproject.toml` (`fail_under = 90`), CI | Cobertura de ramas del motor 95,5 % (2026-11-30, `pytest --cov`) |
