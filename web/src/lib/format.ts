import type { NegotiationStatus, Offer } from "./api";

export function money(v: number | null | undefined, opts: { compact?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const abs = Math.abs(v);
  const digits = abs > 0 && abs < 1 ? 4 : 2;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    notation: opts.compact && abs >= 10000 ? "compact" : "standard",
    minimumFractionDigits: opts.compact ? 0 : digits,
    maximumFractionDigits: opts.compact ? 1 : digits,
  }).format(v);
}

export function num(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return new Intl.NumberFormat("he-IL").format(v);
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined) return "—";
  return `${(v * 100).toFixed(digits)}%`;
}

export function offerText(o: Offer | null | undefined): string {
  if (!o) return "—";
  return `${money(o.unit_price)} · ${o.lead_time_days} ימים`;
}

export function relTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const then = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).getTime();
  const sec = Math.round((Date.now() - then) / 1000);
  const rtf = new Intl.RelativeTimeFormat("he", { numeric: "auto" });
  if (Math.abs(sec) < 60) return "עכשיו";
  if (Math.abs(sec) < 3600) return rtf.format(-Math.round(sec / 60), "minute");
  if (Math.abs(sec) < 86400) return rtf.format(-Math.round(sec / 3600), "hour");
  return rtf.format(-Math.round(sec / 86400), "day");
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("he-IL", { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
}

export const STATUS: Record<NegotiationStatus, { label: string; tone: "info" | "warning" | "success" | "muted" }> = {
  active: { label: "פעיל", tone: "info" },
  needs_attention: { label: "דורש טיפול", tone: "warning" },
  deal: { label: "נסגרה עסקה", tone: "success" },
  closed: { label: "סגור", tone: "muted" },
};

export const ACTION_LABEL: Record<string, string> = {
  rfq: "בקשת הצעת מחיר",
  offer: "הצעה",
  accept: "קבלת הצעה",
  confirm: "אישור עסקה",
  walk_away: "פרישה",
  reminder: "תזכורת",
  decline: "סירוב",
  question: "שאלה",
  unclear: "לא ברור",
};

export const CATEGORY_LABEL: Record<string, string> = { hardware: "קשיחים", chemical: "כימיקלים" };
export const KIND_LABEL: Record<string, string> = { distributor: "מפיץ", manufacturer: "יצרן" };
