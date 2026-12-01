import { useQuery } from "../api";

type Item = { equipment_id: string; manufacturer: string; model: string; current: { revision: number } };

/** Only complete equipment can be chosen for a validated calculation (RF-08). */
export function EquipmentSelect({ category, value, onChange, label, optional = false }:
  { category: string; value: string; onChange: (v: string) => void; label: string; optional?: boolean }) {
  const { result, error } = useQuery<{ equipment: Item[] }>("catalog.list", { category, complete_only: true }, [category]);
  const items = result?.data.equipment ?? [];
  return (
    <label>{label}
      <select required={!optional} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{error ? "Error al cargar el catálogo" : items.length === 0 ? "Sin equipos completos en el catálogo"
          : optional ? "Ninguno" : "Seleccione…"}</option>
        {items.map((e) => <option key={e.equipment_id} value={e.equipment_id}>{e.manufacturer} {e.model} (rev. {e.current.revision})</option>)}
      </select>
    </label>
  );
}
