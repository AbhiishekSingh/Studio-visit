const dFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const dtFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** "2026-11-30" (a calendar date, no time zone) or an ISO timestamp → "30 Nov 2026". */
export function fmtDate(s?: string | null): string {
  if (!s) return "–";
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    const [y, m, d] = s.split("-").map(Number);
    return dFmt.format(new Date(y, m - 1, d));
  }
  return dFmt.format(new Date(s));
}
export function fmtDateTime(s?: string | null): string {
  return s ? dtFmt.format(new Date(s)) : "–";
}
export function fmtTime(s?: string | null): string {
  return s ? new Date(s).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false }) : "";
}

export function qtyFmt(q: string | number, unit?: string): string {
  const n = Number(q);
  const t = Number.isInteger(n) ? String(n) : String(+n.toFixed(2));
  return unit ? `${t} ${unit}` : t;
}
export function daysSince(iso: string): number {
  return Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 86400000));
}
/** Today's date in the browser's zone as YYYY-MM-DD (the server re-checks against the studio's zone). */
export function todayIso(tz?: string): string {
  const d = new Date();
  if (tz) {
    const p = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
    return p;
  }
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10);
}
export function addDays(iso: string, n: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const x = new Date(Date.UTC(y, m - 1, d + n));
  return x.toISOString().slice(0, 10);
}
export function initials(name: string): string {
  return name.split(" ").filter(Boolean).map((x) => x[0]).join("").slice(0, 2).toUpperCase();
}
export function plural(n: number, one: string, many = one + "s"): string {
  return `${n} ${n === 1 ? one : many}`;
}
