// Spanish display labels for engine codes. Unknown codes are shown verbatim, never hidden.

const LABELS: Record<string, string> = {
  on_grid: "Conectado a red (on-grid)",
  hybrid: "Híbrido",
  off_grid: "Aislado (off-grid)",
  draft: "Borrador",
  survey_recorded: "Levantamiento registrado",
  ready_for_calculation: "Listo para cálculo",
  calculated_preliminary: "Calculado preliminar",
  technical_review: "Revisión técnica",
  approved: "Aprobado por revisor",
  measured: "Medido",
  documentary: "Documental",
  estimated: "Estimado",
  unknown: "Desconocido",
  computed: "Calculado",
  info: "Informativo",
  warning: "Advertencia",
  blocking: "Bloqueante",
  valid: "VÁLIDO",
  preliminary: "PRELIMINAR",
  not_computable: "NO CALCULABLE",
  residential: "Residencial",
  commercial: "Comercial",
  industrial: "Industrial",
  other: "Otro",
  single_phase: "Monofásica",
  split_phase: "Fase partida (120/240 V)",
  three_phase: "Trifásica",
  manual: "Manual",
  automatic: "Automática",
  yes: "Sí",
  no: "No",
  critical: "Crítica",
  essential: "Esencial",
  non_critical: "No crítica",
  actual: "Lectura real",
  estimated_by_utility: "Estimada por la distribuidora",
  recorded: "Registrado",
  missing: "Falta",
  conflicting: "Contradictorio",
  site: "Sitio",
  service: "Acometida",
  grounding: "Puesta a tierra",
  protections: "Protecciones",
  backup: "Respaldo y generador",
  existing: "Equipos existentes",
  // calculation outputs
  daily_energy: "Energía diaria",
  installed_power: "Potencia instalada",
  invoice_count: "Facturas",
  covered_days: "Días cubiertos",
  span_days: "Días del historial",
  total_energy: "Energía total",
  average_daily_energy: "Promedio diario",
  normalized_monthly_energy: "Promedio mensual normalizado",
  max_billed_demand: "Demanda máxima facturada",
  peak_hourly_average_power: "Potencia media de la hora pico",
  findings_info: "Hallazgos informativos",
  findings_warning: "Advertencias",
  findings_blocking: "Bloqueos",
  electrical_approval_blocked: "Aprobación eléctrica bloqueada",
};

export const label = (code: string | null | undefined): string => (code == null ? "—" : LABELS[code] ?? code);

export function formatValue(value: unknown, unit?: string | null): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "Sí" : "No";
  if (typeof value === "number") {
    const text = value.toLocaleString("es-DO", { maximumFractionDigits: 3 });
    return unit ? `${text} ${unit}` : text;
  }
  return unit ? `${label(String(value))} ${unit}` : label(String(value));
}
