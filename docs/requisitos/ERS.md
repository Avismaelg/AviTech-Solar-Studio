<!-- Extraído automáticamente de ERS_AviTech_Solar_Engineering_Studio.docx (Rev. 0.1). La fuente de verdad es el .docx; regenerar si cambia. -->

AVITECH SOLUTIONS GROUP

Especificación de requisitosde software

AviTech Solar Engineering Studio

Levantamiento, diagnóstico, dimensionamiento y diseño fotovoltaico para PC

Revisión 0.1  |  Borrador de especificación

Basado en la plantilla IEEE Std 830-1998 suministrada.

Noviembre de 2026  •  República Dominicana

Documento de trabajo para desarrollo y validación técnica. No constituye certificación de un diseño eléctrico.

# Ficha del documento

| Fecha | Revisión | Autor | Verificado dep. calidad |
|---|---|---|---|
| 28/11/2026 | 0.1 | AviTech Solutions Group (propuesta) | Pendiente de revisión |

Descripción: primera especificación integral del producto, basada en el alcance conversado. Sustituye los textos de ejemplo del proyecto Carrito Don Julio presentes en la plantilla original.

## Validación por las partes

| Por el cliente / responsable del producto | Por la empresa suministradora |
|---|---|
| Responsable: técnico promotor de AviTechFirma: pendienteFecha: pendiente | Responsable: equipo de desarrollo por designarFirma: pendienteFecha: pendiente |

## Control de decisiones

| Decisión | Estado |
|---|---|
| Nombre del producto y enfoque local para RD | Propuesta de trabajo; confirmar antes de publicación. |
| MVP: Windows, local, levantamiento y cálculo trazable | Propuesto como primera entrega funcional. |
| Editor 3D, optimización avanzada y automatización OCR | Segunda fase; no bloquean aceptación del MVP. |
| Tecnologías, umbrales de rendimiento y tolerancias | Metas propuestas; validar en pruebas y revisión humana. |
| Normas, tarifas y catálogos | Versiones aplicables pendientes de verificación oficial. |

Origen de la plantilla: Qualitatis, formato basado en IEEE Std 830-1998; se conserva su estructura de capítulos, campos de identificación y clasificación de requisitos.

# Contenido

Ficha del documento2

1 Introducción4

1.1 Propósito · 1.2 Alcance · 1.3 Personal involucrado4

1.4 Definiciones · 1.5 Referencias · 1.6 Resumen5

2 Descripción general6

2.1 Perspectiva · 2.2 Funcionalidad · 2.3 Usuarios6

2.4 Restricciones · 2.5 Dependencias · 2.6 Evolución7

3 Requisitos específicos8

3.1 Interfaces de usuario, hardware, software y comunicación8

3.2 Requisitos funcionales9

3.2.1 Proyectos, evidencias y levantamiento9

3.2.2 Diagnóstico y consumo energético10

3.2.3 Geometría y catálogo11

3.2.4 Ingeniería fotovoltaica12

3.2.5 Ingeniería eléctrica y respaldo13

3.2.6 Simulación y finanzas14

3.2.7 Entregables y cierre15

3.2.8 Funciones avanzadas16

3.3 Requisitos no funcionales17

3.3.1 Rendimiento · 3.3.2 Seguridad · 3.3.3 Fiabilidad17

3.3.4 Disponibilidad · 3.3.5 Mantenibilidad · 3.3.6 Portabilidad18

3.4 Otros requisitos18

4 Apéndices19

A. Modelo de datos y flujo de estados19

B. Casos de prueba y criterios de liberación20

C. Decisiones pendientes y plan de ejecución21

Índice de esta revisión. Los encabezados de Word permiten navegar y regenerar el índice cuando se edite el documento.

# 1 Introducción

AviTech Solar Engineering Studio (ASES) es una aplicación de escritorio para convertir un levantamiento técnico de campo en un proyecto fotovoltaico verificable. Prioriza la calidad de las entradas, el diagnóstico y la reproducibilidad de los resultados frente a una calculadora genérica o una interfaz meramente demostrativa.

## 1.1 Propósito

Definir qué debe hacer el software, cómo debe comportarse ante datos insuficientes y cómo se verificará su cumplimiento. La ERS sirve de contrato técnico entre el responsable del producto, los desarrolladores (incluido Claude Code como asistente) y los revisores eléctricos, energéticos y de calidad.

## 1.2 Alcance

MVP: proyectos residenciales y comerciales de baja tensión, con sistemas conectados a red, híbridos y aislados dentro de topologías soportadas; levantamiento manual asistido, facturas y cargas, geometría básica, catálogo documentado, dimensionamiento, simulación horaria, evaluación económica, informes y persistencia local. El alcance inicial contempla un único usuario por estación de trabajo.

Fase 2: editor 3D y sombras, OCR, optimización multiobjetivo, diagramas avanzados, integración con instrumentos y ampliación a configuraciones complejas. Quedan fuera del MVP: control remoto de equipos energizados, trámites automáticos de interconexión, certificación estructural, diseño de media tensión y sustitución de profesionales autorizados.

## 1.3 Personal involucrado

| Rol / nombre | Categoría y responsabilidades | Contacto / aprobación |
|---|---|---|
| Técnico promotor (AviTech) | Responsable del producto; levantamiento, requisitos y pruebas de campo. | Por confirmar / pendiente |
| Equipo de software (por asignar) | Arquitectura, integración, interfaz, pruebas y distribución. Claude Code es herramienta, no firmante. | Por confirmar / pendiente |
| Revisor eléctrico / estructural (por asignar) | Valida límites, reglas de seguridad y estudios aplicables. | Por confirmar / pendiente |
| QA (por asignar) | Verificación independiente, trazabilidad y liberación. | Por confirmar / pendiente |

No se atribuyen firmas, credenciales profesionales ni aprobaciones no suministradas.

## 1.4 Definiciones, acrónimos y abreviaturas

| Término | Definición |
|---|---|
| FV / PV; kWp | Fotovoltaico; potencia pico DC nominal a condiciones STC. |
| STC; HSP; PR | Condiciones estándar de ensayo; horas solares pico; factor de rendimiento. |
| Voc, Vmp, Isc, Imp | Tensión de circuito abierto, tensión MPP, corriente de cortocircuito y corriente MPP. |
| MPPT; string | Seguimiento del punto de máxima potencia; cadena de módulos en serie. |
| SOC; DoD; BMS | Estado de carga, profundidad de descarga, sistema de gestión de batería. |
| SPD; AC/DC; EPP | Protección contra sobretensiones; corriente alterna/continua; protección personal. |
| TMY; POA | Año meteorológico típico; irradiancia en plano del generador. |
| BOM; VAN; TIR | Lista de materiales; valor actual neto; tasa interna de retorno. |
| MVP; RF; RNF; RI | Producto mínimo viable; requisito funcional, no funcional y de interfaz. |
| Dato verificado / estimado | Medición o documento revisado / supuesto explícito no confirmado. |

## 1.5 Referencias

| Ref. | Título / ruta | Fecha / autor |
|---|---|---|
| P | Alcance y decisiones del producto — conversación de definición. | Nov. 2026 / AviTech |
| T | Plantilla ERS IEEE Std 830-1998 suministrada. | 1998 (estándar) / IEEE; formato Qualitatis |
| E | IEC 62548-1, IEC 62446-1, IEC 60364-7-712; fichas de fabricante. Consultar edición y aplicabilidad. | Por verificar / IEC y fabricantes |
| RD | Reglas de generación distribuida, tarifas y procedimientos — sie.gob.do; cne.gob.do; distribuidoras. | Vigencia por verificar / organismos RD |
| M | pvlib-python.readthedocs.io; re.jrc.ec.europa.eu/pvg_tools/en/; sam.nrel.gov. | Versiones por fijar / pvlib, JRC, NREL |

Las referencias E, RD y M son fuentes candidatas para implementación y verificación, no una declaración de cumplimiento ni una auditoría normativa realizada.

## 1.6 Resumen

El capítulo 2 describe el entorno y los usuarios. El capítulo 3 define interfaces, requisitos funcionales y restricciones de calidad. Los apéndices establecen datos mínimos, pruebas y condiciones de liberación.

# 2 Descripción general

## 2.1 Perspectiva del producto

Aplicación independiente de escritorio, con motor de ingeniería local y servicios externos opcionales. El usuario conserva el expediente del proyecto en su PC; el programa no requiere una cuenta de IA para cálculos ni para generar informes.

| Componente | Responsabilidad y relación |
|---|---|
| Espacio de trabajo | Gestiona expedientes, entradas, revisión y resultados; llama al motor mediante contratos tipados. |
| Motor de ingeniería | Calcula de forma determinista; valida restricciones; genera resultados y evidencias. |
| Persistencia local | SQLite y archivos de evidencia; guarda versiones de datos, reglas y cálculos. |
| Adaptadores externos | Meteorología, catálogos y fuentes regulatorias; importación explícita y caché local. |
| Asistente opcional | OCR, extracción y explicación; no sustituye reglas ni modifica valores sin autorización. |

## 2.2 Funcionalidad del producto

Flujo: crear proyecto → importar/registrar datos → revisar levantamiento → diagnosticar → elegir configuración → calcular → simular → comparar costos → generar informe → revisión técnica. Los cambios en una entrada invalidan únicamente los resultados dependientes y exigen recalcular antes de exportar una revisión.

## 2.3 Características de los usuarios

| Tipo de usuario | Formación / habilidades | Actividades |
|---|---|---|
| Técnico FV | Electricidad y energía solar; mediciones de campo. | Recopilar datos, diseñar preliminarmente y revisar alertas. |
| Ingeniero revisor | Competencia profesional según alcance; normas, estructuras y protecciones. | Validar diseño, reglas y limitaciones; firmar fuera o registrar revisión. |
| Responsable comercial | Costos, cotización y trato con clientes. | Revisar propuesta financiera sin alterar cálculos técnicos aprobados. |
| Administrador / desarrollador | Software, bases de datos y control de versiones. | Actualizar catálogos, reglas, respaldos y aplicación. |

Los roles describen responsabilidades; el control multiusuario centralizado queda fuera del MVP.

## 2.4 Restricciones

Windows 11 x64 como objetivo inicial; operación local; interfaz en español; unidades SI, DOP y USD; sin dependencias de una IA para funciones esenciales. El instalador debe incluir el motor y sus dependencias, sin requerir instalación manual de Python.

Arquitectura propuesta: Tauri/Rust + React/TypeScript para escritorio, Python para ingeniería (pvlib, NumPy, SciPy, Pandas, Pint), SQLite para persistencia, Shapely para geometría y Three.js para fase 2. Se permiten sustituciones justificadas mediante registros de decisión arquitectónica (ADR), manteniendo los contratos y pruebas.

El sistema no debe recomendar diseños inseguros, aprobar estructuras, manipular equipos en vivo ni presentar como verificados datos estimados. Las normas y tarifas deberán ser identificables por jurisdicción, vigencia, versión y fuente.

## 2.5 Suposiciones y dependencias

| Dependencia | Comportamiento si falta o cambia |
|---|---|
| Mediciones y facturas | Registrar ausencia y nivel de confianza; no inventar datos. Solicitar mediciones adicionales según topología. |
| Meteorología horaria | Usar caché válida o importar fichero documentado; si no existe, limitarse a estimación preliminar identificada. |
| Fichas de equipos | Bloquear validación de compatibilidad cuando falte un parámetro obligatorio. |
| Reglas y tarifas | Advertir vigencia desconocida; bloquear validación normativa cuando no exista regla aplicable. |
| Hardware de PC | Metas sobre equipo de referencia: 4 núcleos, 8 GB RAM, SSD; verificar rendimiento real. |
| Acceso a internet | Solo necesario para descargar/actualizar datos externos y funciones IA opcionales. |

## 2.6 Evolución previsible del sistema

Fase 2 incorporará geometría 3D, análisis de sombras temporal, optimización de diseños, extracción asistida de documentos, diagramas eléctricos avanzados y exportación de planos. Fases posteriores podrán añadir colaboración, mediciones de instrumentos y proyectos industriales tras validar alcance y reglas correspondientes. No se promete compatibilidad universal ni precisión automática por fotografía.

# 3 Requisitos específicos

Los identificadores son estables. P = alcance del producto; E = ingeniería y seguridad; M = metodología científica; RD = adaptación local; T = calidad documental. Prioridad y fase indican el compromiso propuesto. La aceptación se verifica con datos de prueba identificados, sin afirmar que el software ya existe.

## 3.1 Requisitos comunes de los interfaces

### 3.1.1 Interfaces de usuario

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RI-01 · Espacio de trabajo | Requisito · P · Alta | Navegación por proyecto, formulario dinámico, editor central, panel de propiedades y alertas; temas claro/oscuro. Prueba: completar un flujo sin acciones ficticias. |
| RI-02 · Entradas y salidas | Requisito · P · Alta | Etiquetas de unidades, estados de procedencia y errores junto al campo; exportación PDF/CSV. Prueba: entrada inválida muestra causa y no se guarda como válida. |

### 3.1.2 Interfaces de hardware

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RI-03 · PC e instrumentos | Requisito · P · Alta | Teclado, ratón, pantalla y archivos del sistema; mediciones manuales o CSV de instrumentos. Prueba: importar CSV sin hardware conectado; control directo de equipos: NA en MVP. |

### 3.1.3 Interfaces de software

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RI-04 · Motor y datos | Requisito · M · Alta | Contrato JSON versionado entre UI y motor: unidades, entradas, resultados, advertencias, errores y versión; SQLite con migraciones. Prueba: contrato inválido rechazado. |
| RI-05 · Intercambio | Requisito · P · Alta | PDF/JPG/PNG para evidencia; CSV UTF-8 para lecturas y resultados; formatos meteorológicos documentados. Prueba: archivo inválido no corrompe proyecto. |

### 3.1.4 Interfaces de comunicación

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RI-06 · Servicios externos | Restricción · P · Alta | HTTPS, tiempo de espera, reintentos limitados, caché y consentimiento para enviar datos. Prueba: red desconectada no bloquea operación local. |

## 3.2 Requisitos funcionales

### 3.2.1 Proyectos, evidencias y levantamiento

| Número de requisito | RF-01 |
|---|---|
| Nombre de requisito | Expediente y versiones del proyecto |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Crear, abrir, duplicar, archivar y buscar proyectos con UUID, cliente, ubicación, objetivo, responsable, estado y revisión. Guardar localmente sin cuenta; cada revisión aprobada queda inmutable.

Aceptación: Crear dos proyectos, cerrar la app y reabrir; sus datos permanecen separados. Duplicar genera nuevo UUID.

| Número de requisito | RF-02 |
|---|---|
| Nombre de requisito | Levantamiento técnico adaptativo |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Solicitar ubicación, tipo de inmueble, topología, acometida, tensión, frecuencia, breaker, conductores, puesta a tierra, protecciones, generador, inversor/batería existentes, distancias y acceso. Adaptar campos al sistema elegido; registrar desconocido y motivo.

Aceptación: Seleccionar híbrido con generador exige datos de transferencia y cargas críticas; no exige batería en on-grid sin respaldo.

| Número de requisito | RF-03 |
|---|---|
| Nombre de requisito | Evidencia y procedencia de datos |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Adjuntar fotografías, planos y facturas; asociar cada lectura a fecha, instrumento, método, unidad, operador y evidencia cuando exista. Clasificar medido, documental, estimado o desconocido; conservar original y correcciones.

Aceptación: Editar una medición conserva valor previo; una evidencia eliminada o inaccesible produce alerta y no se considera disponible.

### 3.2.2 Diagnóstico y consumo energético

| Número de requisito | RF-04 |
|---|---|
| Nombre de requisito | Facturación y series de consumo |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Registrar/importar hasta 12 o más facturas con período, kWh, demanda si aplica, tarifa, cargos y moneda. Detectar duplicados, períodos solapados, lecturas faltantes y días reales; calcular promedios normalizados.

Aceptación: Dos facturas del mismo período no se suman; ausencia de meses se informa, sin completar automáticamente con datos ficticios.

| Número de requisito | RF-05 |
|---|---|
| Nombre de requisito | Inventario de cargas y perfiles |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Registrar potencia, cantidad, horas, simultaneidad, factor de utilización, fase, arranque y criticidad. Importar perfiles horarios CSV con zona horaria, resolución y unidades; generar perfil estimado explícito cuando no haya medición.

Aceptación: Con 2 cargas de 1 kW durante 3 h, consumo de 6 kWh; picos no se confunden con energía; perfil horario integra el total esperado.

| Número de requisito | RF-06 |
|---|---|
| Nombre de requisito | Diagnóstico de instalación y faltantes |
| Tipo | Requisito |
| Fuente del requisito | E — Seguridad; P |
| Prioridad del requisito | Alta / Esencial · MVP |

Evaluar coherencia de tensión, fases, corrientes, capacidad de tablero, evidencias de puesta a tierra, obstáculos y riesgos. Clasificar hallazgos en informativo, advertencia y bloqueante; solicitar evidencia adicional. No inferir diagnóstico definitivo de una lectura aislada.

Aceptación: Puesta a tierra sin verificación genera bloqueo de aprobación eléctrica; una diferencia entre fases produce solicitud de revisión, no diagnóstico concluyente.

### 3.2.3 Geometría y catálogo

| Número de requisito | RF-07 |
|---|---|
| Nombre de requisito | Geometría de techo y área utilizable |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Registrar polígonos o superficies rectangulares, orientación, inclinación, altura, obstáculos, zonas excluidas, pasillos y distancia a bordes. Permitir croquis 2D con escala y cálculo del área neta; marcar estructura como pendiente de validación.

Aceptación: Área de 10 × 8 m con zona excluida de 2 × 3 m = 74 m² antes de otras restricciones; obstáculos solapados no se restan dos veces.

| Número de requisito | RF-08 |
|---|---|
| Nombre de requisito | Catálogo trazable de equipos |
| Tipo | Requisito |
| Fuente del requisito | E — Fabricantes; P |
| Prioridad del requisito | Alta / Esencial · MVP |

Mantener modelos y revisiones de paneles, inversores, baterías y protecciones. Capturar Voc/Vmp/Isc/Imp, coeficientes, dimensiones, rangos MPPT, límites absolutos, corrientes por entrada, potencia, BMS y compatibilidad; guardar ficha y fuente.

Aceptación: Equipo sin Voc o sin rango MPPT requerido no participa en selección validada; modificación de ficha crea revisión nueva.

| Número de requisito | RF-09 |
|---|---|
| Nombre de requisito | Distribución preliminar de módulos |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Ubicar módulos reales sobre polígonos mediante dimensiones, separación, orientación y exclusiones. Mostrar cantidad física, área y coordenadas; rechazar colisiones y elementos fuera del área. Sombras no modeladas se marcan como incertidumbre.

Aceptación: Ningún módulo invade obstáculo o borde excluido; cambiar modelo recalcula distribución. Área suficiente por sí sola no implica que todos los módulos caben.

### 3.2.4 Ingeniería fotovoltaica

| Número de requisito | RF-10 |
|---|---|
| Nombre de requisito | Dimensionamiento de potencia FV |
| Tipo | Requisito |
| Fuente del requisito | M — Modelos; P |
| Prioridad del requisito | Alta / Esencial · MVP |

Calcular estimación inicial Pdc = Eobjetivo/(HSP × PR), con unidades coherentes y supuestos editables; redondear módulos al entero superior y comprobar espacio. Distinguir estimación de simulación horaria y no garantizar cobertura.

Aceptación: 20 kWh/día, 5 HSP y PR 0,8 → 5 kWp; módulos de 580 W → 9 módulos y 5,22 kWp. HSP o PR nulos se rechazan.

| Número de requisito | RF-11 |
|---|---|
| Nombre de requisito | Configuración y validación de strings |
| Tipo | Requisito |
| Fuente del requisito | E — Fichas y reglas |
| Prioridad del requisito | Alta / Esencial · MVP |

Enumerar longitudes serie/paralelo por MPPT. Corregir Voc/Vmp con coeficientes y temperaturas de diseño documentadas; verificar tensión DC máxima, ventana MPPT, arranque, corriente operativa y de cortocircuito por entrada y total según ficha; aplicar límites y márgenes documentados.

Aceptación: Un string cuya Voc corregida supere el límite absoluto se rechaza; falta de temperatura o límite crítico impide validación. Mostrar ecuación y datos de cada prueba.

| Número de requisito | RF-12 |
|---|---|
| Nombre de requisito | Selección de inversor y topología |
| Tipo | Requisito |
| Fuente del requisito | E — Fabricantes; RD |
| Prioridad del requisito | Alta / Esencial · MVP |

Verificar tipo de red, fases, frecuencia, potencia AC, relación DC/AC admitida, MPPT, exportación, respaldo y compatibilidad de equipos; evitar alimentar red en modo isla salvo arquitectura aprobada.

Aceptación: Un inversor no compatible con el suministro se excluye; si no existe solución válida, se explica la restricción sin seleccionar un sustituto ficticio.

### 3.2.5 Ingeniería eléctrica y respaldo

| Número de requisito | RF-13 |
|---|---|
| Nombre de requisito | Conductores y rutas AC/DC |
| Tipo | Requisito |
| Fuente del requisito | E — Reglas eléctricas |
| Prioridad del requisito | Alta / Esencial · MVP |

Registrar recorrido unidireccional, material, sección, método de instalación, temperatura, agrupamiento y condiciones de terminales. Evaluar ampacidad corregida y caída de tensión por topología; seleccionar sección normalizada según reglas aplicables.

Aceptación: En circuito DC de ida y vuelta, 20 m, 10 A, cobre ρ=0,0175 Ω·mm²/m y 4 mm² → 1,75 V a condiciones de referencia; sin método de instalación no validar ampacidad.

| Número de requisito | RF-14 |
|---|---|
| Nombre de requisito | Protecciones, puesta a tierra e interconexión |
| Tipo | Requisito |
| Fuente del requisito | E — Seguridad; RD |
| Prioridad del requisito | Alta / Esencial · MVP |

Evaluar protecciones AC/DC, capacidad de interrupción, tensión nominal, polaridad, corriente inversa de strings, seccionamiento, SPD y puesta a tierra; considerar corriente de falla y límites del tablero. Registrar revisión de interconexión y estructura; no emitir aprobación automática.

Aceptación: Fusible con tensión DC insuficiente o interruptor con capacidad de interrupción inferior a falla disponible se rechaza; sin datos críticos se bloquea validación.

| Número de requisito | RF-15 |
|---|---|
| Nombre de requisito | Dimensionamiento de baterías y respaldo |
| Tipo | Requisito |
| Fuente del requisito | E — Fabricantes; M |
| Prioridad del requisito | Alta / Esencial · MVP |

Calcular energía útil y nominal desde cargas críticas, autonomía, DoD, eficiencia y reserva; validar potencia continua/pico, límites de corriente, tensión, BMS y compatibilidad con inversor. Simular SOC y límites de carga/descarga.

Aceptación: Carga de 1 kW por 4 h, DoD 0,8 y eficiencia 0,9 → 5,56 kWh nominales antes de reserva; batería incompatible se rechaza.

### 3.2.6 Simulación y finanzas

| Número de requisito | RF-16 |
|---|---|
| Nombre de requisito | Meteorología y simulación horaria |
| Tipo | Requisito |
| Fuente del requisito | M — Modelos científicos |
| Prioridad del requisito | Alta / Esencial · MVP |

Importar TMY o serie histórica de recurso solar, temperatura y otros campos requeridos, con coordenadas, fuente, fecha, zona horaria y cobertura. Modelar POA, temperatura, pérdidas, potencia DC, eficiencia y recorte AC. Simular 8.760 horas de año típico no bisiesto, o conservar calendario real de serie histórica.

Aceptación: Año típico incompleto se rechaza o se marca no apto; potencia nocturna FV cero y energía anual igual a la suma horaria; comparar con pvlib/SAM bajo entradas equivalentes.

| Número de requisito | RF-17 |
|---|---|
| Nombre de requisito | Balance energético y apagones |
| Tipo | Requisito |
| Fuente del requisito | M — Simulación; E |
| Prioridad del requisito | Alta / Esencial · MVP |

Simular por intervalo consumo, generación, importación, exportación, carga/descarga, recorte y energía no servida; aplicar límites de SOC, potencia y estrategia de despacho. On-grid sin respaldo deja de alimentar cargas durante apagones según topología.

Aceptación: En cada intervalo se conserva energía dentro de tolerancia; SOC no supera límites; apagón sin respaldo registra energía no servida.

| Número de requisito | RF-18 |
|---|---|
| Nombre de requisito | Evaluación económica y escenarios |
| Tipo | Requisito |
| Fuente del requisito | P — Economía; RD |
| Prioridad del requisito | Alta / Esencial · MVP |

Registrar BOM, instalación, O&M, reposiciones, degradación, tarifa, cargos, compensación, horizonte, descuento y moneda. Calcular flujo anual, ahorro, retorno simple, VAN y TIR cuando sea definida. Mostrar comparación base/sistema y sensibilidad de variables; no valorar exportación sin regla.

Aceptación: Flujo de inversión 100.000 y ahorro neto anual constante 20.000 produce retorno simple de 5 años; tarifa desconocida bloquea ahorro monetario validado.

### 3.2.7 Entregables y cierre

| Número de requisito | RF-19 |
|---|---|
| Nombre de requisito | Comparación y lista de materiales |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Permitir al menos tres alternativas manuales por expediente, con equipos reales, cantidades, costos y métricas calculadas; derivar BOM de la configuración, incluyendo accesorios explícitos y pendientes. Marcar toda alternativa inviable.

Aceptación: Cambiar cantidad de módulos actualiza BOM, potencia y costos; una configuración incompatible no se marca como recomendada.

| Número de requisito | RF-20 |
|---|---|
| Nombre de requisito | Informe técnico, memoria y cotización |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Alta / Esencial · MVP |

Generar PDF con datos del cliente, fotos autorizadas, croquis, entradas, fuentes, reglas, fórmulas, resultados, alertas, BOM y estimación comercial; exportar CSV de resultados. Generar representación unifilar básica de topologías soportadas, marcada preliminar.

Aceptación: Exportación coincide con revisión calculada; si hay bloqueos, sello PRELIMINAR / NO VALIDADO visible. No exporta una revisión como aprobada sin revisión humana.

| Número de requisito | RF-21 |
|---|---|
| Nombre de requisito | Trazabilidad, invalidación y aprobación |
| Tipo | Requisito |
| Fuente del requisito | T — Trazabilidad; E |
| Prioridad del requisito | Alta / Esencial · MVP |

Guardar entradas normalizadas, versión del catálogo, reglas, motor, archivo meteorológico y parámetros de cada ejecución. Cambios invalidan resultados dependientes; aprobación registra revisor, fecha y alcance, sin sustituir firma legal ni ocultar alertas.

Aceptación: Modificar Voc invalida strings y entregables dependientes; una revisión histórica conserva resultados; con bloqueo crítico no permite cambiar a aprobado.

### 3.2.8 Funciones avanzadas

| Número de requisito | RF-22 |
|---|---|
| Nombre de requisito | Modelado 3D y sombras temporales |
| Tipo | Requisito |
| Fuente del requisito | M — Modelos; P |
| Prioridad del requisito | Media / Deseado · Fase 2 |

Modelar superficies, alturas y obstáculos con coordenadas; calcular posición solar y sombras directas por intervalo, documentando tratamiento difuso y pérdidas. Comparar geometrías sin sobreescribir base.

Aceptación: Obstáculo de altura conocida reproduce longitud de sombra analítica en escena simple dentro de tolerancia acordada.

| Número de requisito | RF-23 |
|---|---|
| Nombre de requisito | Optimización de alternativas |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Media / Deseado · Fase 2 |

Explorar configuraciones factibles y ordenar por costo, VAN, generación, autoconsumo y energía no servida. Mostrar restricciones, objetivos, supuestos y alternativas no dominadas; no seleccionar violaciones de reglas.

Aceptación: Con conjunto pequeño enumerado, solución devuelta coincide con conjunto factible y objetivo seleccionado.

| Número de requisito | RF-24 |
|---|---|
| Nombre de requisito | Extracción asistida e IA explicativa |
| Tipo | Requisito |
| Fuente del requisito | P — Alcance acordado |
| Prioridad del requisito | Media / Deseado · Fase 2 |

Extraer datos de facturas/fichas, mostrar documento, página, campo y confianza; exigir aceptación humana antes de guardar. IA explica resultados del motor y sugiere datos faltantes, sin calcular ni aprobar por sí misma.

Aceptación: Documento ambiguo no se convierte en dato validado; desconectar IA no altera cálculos ni funciones MVP.

## 3.3 Requisitos no funcionales

Metas iniciales sujetas a medición en el equipo de referencia y aceptación del responsable. Las pruebas de rendimiento emplearán datos locales, sin latencia de servicios externos.

### 3.3.1 Requisitos de rendimiento

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-01 · Respuesta | Requisito · P · Alta | P95 ≤ 300 ms para edición/validación local de campos; sobre 100 operaciones representativas. |
| RNF-02 · Cálculo | Requisito · P · Alta | Simulación anual de una alternativa residencial ≤ 30 s y exportación PDF de 30 páginas ≤ 15 s en equipo de referencia. Mostrar progreso y permitir cancelación segura. |
| RNF-03 · Capacidad | Requisito · P · Media | Manejar 100 proyectos, 100 cargas por proyecto y 10.000 equipos catalogados; búsqueda local P95 ≤ 2 s. |

### 3.3.2 Seguridad

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-04 · Privacidad | Restricción · P · Alta | No transmitir documentos, fotos ni datos de cliente sin consentimiento informado; secretos en almacén seguro del SO; logs sin credenciales. Verificar tráfico y registros. |
| RNF-05 · Integridad | Restricción · E · Alta | Validar tipos, tamaños y rutas de archivos; parametrizar SQL; bloquear código ejecutable en importaciones; checksum para evidencia y datos críticos. Pruebas de archivos malformados. |
| RNF-06 · Respaldos | Requisito · P · Alta | Exportar copia consistente de BD, archivos y manifiesto; verificar hashes y restaurar sin sobrescribir original sin confirmación. Ensayo de restauración. |

### 3.3.3 Fiabilidad

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-07 · Reproducibilidad | Requisito · M · Alta | Mismas entradas, versiones y parámetros producen resultados equivalentes dentro de tolerancia numérica; ejecutar regresión en CI. |
| RNF-08 · Recuperación | Requisito · P · Alta | Transacciones atómicas; recuperar última escritura confirmada después de cierre abrupto. Ensayar 20 interrupciones sin corrupción ni pérdida de datos confirmados. |

### 3.3.4 Disponibilidad

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-09 · Offline | Requisito · P · Alta | 100 % de funciones esenciales con datos locales suficientes, sin autenticación remota. Ejecutar flujo completo con red deshabilitada. |
| RNF-10 · Degradación | Requisito · P · Alta | Servicios externos con error visible y reintento controlado; conservar edición local y caché. Simular timeout y respuesta inválida. |

### 3.3.5 Mantenibilidad

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-11 · Pruebas | Restricción · T · Alta | CI ejecuta pruebas unitarias, integración y E2E; cobertura de ramas ≥ 90 % en motor crítico, con casos límite y trazabilidad RF-prueba. Cero fallos críticos abiertos. |
| RNF-12 · Versiones | Requisito · T · Alta | Migraciones reversibles o copia previa, changelog, dependencias fijadas, reglas separadas del código. Probar actualización y recuperación de una versión anterior. |

### 3.3.6 Portabilidad

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RNF-13 · Instalación | Requisito · P · Alta | Instalador Windows 11 x64 autónomo; sin Python manual; ejecutar prueba en máquina limpia con usuario estándar cuando proceda. |
| RNF-14 · Núcleo portable | Restricción · P · Media | Motor Python sin llamadas específicas del SO fuera de adaptadores; formato de proyecto exportable. Ejecutar pruebas del núcleo en Windows y Linux en CI. |

## 3.4 Otros requisitos

| ID / nombre | Tipo · fuente · prioridad | Descripción y criterio de aceptación |
|---|---|---|
| RO-01 · Normativa RD | Restricción · RD · Alta | Reglas y tarifas con fuente oficial, fecha y alcance; revisión humana antes de activarlas. Sin vigencia confirmada, no declarar cumplimiento ni aprobación de distribuidora. |
| RO-02 · Licencias y seguridad | Restricción · E · Alta | Revisar licencias de dependencias, datos y fichas; no distribuir datos sin permiso. Documentar límites del diseño y requisitos de seguridad de campo. |

# 4 Apéndices

## A. Modelo de datos y flujo de estados

| Entidad | Campos esenciales / relaciones |
|---|---|
| Proyecto / Cliente | UUID, ubicación, tipo, contacto, consentimiento, objetivo, topología, revisión. |
| Levantamiento / Medición | Proyecto, parámetro, valor, unidad, fecha, método, instrumento, procedencia, evidencia, estado. |
| Factura / Carga / Perfil | Período, energía, demanda, tarifa; potencia, horas, fase, criticidad; serie, zona horaria, resolución. |
| Superficie / Obstáculo | Geometría, escala, inclinación, azimut, altura, exclusiones, condición estructural. |
| Equipo / Revisión de ficha | Fabricante, modelo, parámetros, unidades, fuente, fecha, checksum, revisión aprobada. |
| Configuración / Circuito | Equipos y revisiones, strings, MPPT, rutas, conductores, protecciones, batería y reglas. |
| Regla / Tarifa / Clima | Jurisdicción, versión, vigencia, fuente, parámetros, cobertura, archivo original. |
| Ejecución / Hallazgo | Hash de entradas, versión motor y reglas, resultados, severidad, causa y estado. |
| Cotización / Informe | Revisión, BOM, costos, moneda, resultados asociados, estado y archivo exportado. |
| Auditoría / Revisión | Actor, fecha, operación, valor anterior/nuevo, motivo, alcance y firma si aplica. |

## Estados del expediente

Borrador → levantamiento registrado → listo para cálculo → calculado preliminar → revisión técnica → aprobado por revisor. Un hallazgo bloqueante impide transición a aprobado. Un cambio en entradas dependientes devuelve la revisión activa a pendiente de recálculo; la anterior se conserva.

## Contrato de resultado

Toda ejecución debe producir: identificador, entradas con unidades, versión del método, resultados con unidades, fuentes, advertencias, errores, restricciones y estado (válido, preliminar o no calculable). Un error no se representa como cero ni como resultado exitoso.

El esquema definitivo y migraciones serán entregables de arquitectura, no se da por implementado en esta ERS.

## B. Casos de prueba y criterios de liberación

| Prueba | RF / RNF | Resultado esperado |
|---|---|---|
| CP-01 · Persistencia | 01–03, 06/08 RNF | Reapertura, historial y recuperación de datos sin pérdida de escrituras confirmadas. |
| CP-02 · Facturas y cargas | 04–05 | Duplicado detectado; cálculo 6 kWh en caso descrito; perfil con unidades correctas. |
| CP-03 · Geometría | 07, 09 | 74 m² en ejemplo; no colisiones; exclusiones no duplicadas. |
| CP-04 · FV preliminar | 10 | 5 kWp y 9 módulos de 580 W; rechazo de HSP=0. |
| CP-05 · Límites eléctricos | 08, 11–14 | Rechazo de Voc excesivo, ficha incompleta, inversor incompatible y protección insuficiente. |
| CP-06 · Batería | 15 | 5,56 kWh nominales en caso idealizado; respeto de SOC y compatibilidad. |
| CP-07 · Simulación | 16–17 | Serie válida, balance energético, ausencia de generación nocturna, recorte y respaldo correctos. |
| CP-08 · Finanzas y BOM | 18–19 | Retorno de 5 años en caso simple; exportación no valorada sin regla; cantidades coherentes. |
| CP-09 · Informe y revisión | 20–21 | PDF trazable, marca preliminar y bloqueo de aprobación con faltantes críticos. |
| CP-10 · Operación offline | RI-06, RNF-09/10/13 | Flujo MVP en Windows limpio, sin red, con archivos locales suficientes. |
| CP-11 · Seguridad y QA | RNF-01–08,11–14 | Pruebas de rendimiento, archivos inválidos, respaldo, actualización y regresión. |
| CP-12 · Fase 2 | 22–24 | Sombras de referencia, óptimo enumerado, OCR revisado; IA no modifica cálculos. |

## Criterios de liberación MVP

Todos los RF-01 a RF-21, RI y RNF de prioridad alta y RO aplicables pasan sus pruebas; cero defectos críticos o altos sin resolver en cálculos, integridad o seguridad; revisión de reglas por profesional competente; comparación contra casos manuales y simulador de referencia con entradas equivalentes. Meta provisional: diferencia anual ≤ 5 % frente al modelo de referencia configurado de forma equivalente, investigar desviaciones; no equivale a precisión garantizada en campo.

Validación piloto propuesta: al menos tres expedientes reales anonimizados (on-grid, híbrido y aislado) revisados por un técnico y un revisor competente. Cualquier topología no validada se excluye de la liberación.

## C. Decisiones pendientes y plan de ejecución

| Decisión pendiente | Acción necesaria antes de la liberación |
|---|---|
| Reglas eléctricas y RD | Confirmar ediciones, aplicabilidad, trámites, tarifas y límites con fuentes oficiales y revisor competente. |
| Datos y catálogos | Seleccionar primeros fabricantes/modelos, licencias y fuente meteorológica con cobertura para RD. |
| Topologías soportadas | Definir variantes exactas y excluir las que no tengan pruebas ni reglas completas. |
| Hardware y tolerancias | Medir metas de rendimiento; aprobar tolerancias numéricas y de simulación con casos de referencia. |
| Roles, contactos y firmas | Asignar personas responsables, revisión de calidad y aprobación del producto. |
| Identidad comercial | Confirmar nombre, marca gráfica, licencia comercial y política de tratamiento de datos. |

## Secuencia de desarrollo propuesta

| Etapa | Entregable verificable |
|---|---|
| 1. Base y levantamiento | Proyecto local, persistencia, mediciones, evidencias y diagnóstico; pruebas RF-01–06. |
| 2. Ingeniería | Geometría, catálogo y cálculos RF-07–15 con casos manuales y límites documentados. |
| 3. Simulación y economía | RF-16–19; importación real, balance horario y escenarios reproducibles. |
| 4. Documentación y entrega | RF-20–21, instalador, pruebas E2E, revisión de seguridad y piloto de campo. |
| 5. Ampliación | RF-22–24 solo después de estabilizar el MVP. |

## Instrucciones de ejecución para Claude Code

Mantener CLAUDE.md, arquitectura y ADR, matriz RF→pruebas, fixtures de prueba aislados y CI. Implementar una etapa vertical a la vez; ejecutar pruebas y registrar comandos/resultados antes de declarar terminado. Prohibidos botones sin acción, datos ficticios como producción, fórmulas sin fuente y afirmaciones de cumplimiento sin revisión. Entregar código, documentación, migraciones, instalador y lista de limitaciones.

Fin de la ERS • Revisión 0.1 • Pendiente de aprobación.

