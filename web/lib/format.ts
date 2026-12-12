export function dateLabel(value: string | null) {
  if (!value) return "—";
  const date = new Date(/T\d\d:\d\d.*(Z|[+-]\d\d:\d\d)$/.test(value) || !value.includes("T") ? value : value + "Z");
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", year:"numeric", timeZone:"Asia/Kolkata",
  }).format(date);
}
export function deadlineLabel(value: string | null) {
  if (!value) return "—";
  const date = new Date(/(Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + "Z");
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Kolkata",
  }).format(date);
}
export const fieldLabel = (key: string) => ({
  fob_value: "FOB value", hs_code: "HS code", gross_weight_kg: "Gross weight (kg)", net_weight_kg: "Net weight (kg)",
}[key] ?? key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()));
export const filename = (path: string) => (path.split(/[\\/]/).at(-1) ?? path).replace(/^[a-f0-9]{8,64}_/i, "");
