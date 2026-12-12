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
}[key] ?? key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()).replace(/\b(Po|Iec|Hs|Fob|Pl|Ci|Sb|Si)\b/g, w => w.toUpperCase()));
export const filename = (path: string) => (path.split(/[\\/]/).at(-1) ?? path).replace(/^[a-f0-9]{8,64}_/i, "");

const parseUtc = (value: string) => new Date(/(Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + "Z");
/** "in 19h" / "overdue 3h"; urgent when under 24h (or overdue). `now` comes from useNow so render stays pure. */
export function relativeDeadline(value: string | null, now: number): { text: string; urgent: boolean } | null {
  if (!value) return null;
  const ms = parseUtc(value).getTime() - now;
  if (Number.isNaN(ms)) return null;
  const h = Math.abs(ms) / 36e5;
  const span = h < 1 ? `${Math.max(1, Math.round(h * 60))}m` : h < 48 ? `${Math.round(h)}h` : `${Math.round(h / 24)}d`;
  return { text: ms < 0 ? `overdue ${span}` : `in ${span}`, urgent: ms < 24 * 36e5 };
}
export function timeLabel(value: string) {
  const date = parseUtc(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("en-GB", {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata",
  }).format(date);
}
/** Parse an API money value (number or decimal string). Null when absent or not numeric. */
export function asMoney(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}
