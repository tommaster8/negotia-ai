"use client";

import { tr } from "@/lib/i18n";
import { useCallback, useEffect, useState } from "react";

export type Offer = { unit_price: number; lead_time_days: number; payment_days?: number | null };

export type Item = {
  sku: string;
  description: string;
  category: string;
  manufacturer: string;
  quantity: number;
  avg_price: number;
  price_spread: number;
  min_lead_time_days: number;
  need_by_days: number;
  target_price: number;
  red_line_price: number;
  target_lead_time_days: number;
  days_left: number;
};

export type ItemRow = Record<string, string> & {
  sku: string;
  computed: Item | null;
  open_negotiations: number;
};

export type SupplierRow = {
  supplier_id: string;
  name: string;
  email: string;
  country: string;
  kind: string;
  categories: string;
  manufacturers: string;
  quality: number;
  as9100: boolean;
  persona: string;
  negotiations: number;
  deals: number;
  last_contact: string;
  blocked_reasons: string[];
};

export type NegotiationStatus = "active" | "needs_attention" | "deal" | "closed";

export type Message = {
  id: number;
  negotiation_id: number;
  direction: "in" | "out";
  subject: string;
  body: string;
  action: string;
  offer: Offer | null;
  extraction: Record<string, unknown> | null;
  auto: number;
  created_at: string;
  tag?: string;
  sku?: string;
  supplier_name?: string;
};

export type Draft = {
  id: number;
  negotiation_id: number;
  action: string;
  offer: Offer | null;
  subject: string;
  body: string;
  status: string;
  reason: string;
  created_at: string;
  negotiation?: Negotiation;
};

export type Negotiation = {
  id: number;
  tag: string;
  sku: string;
  supplier_id: string;
  supplier_email: string;
  supplier_name: string;
  status: NegotiationStatus;
  round: number;
  note: string;
  last_supplier_offer: Offer | null;
  last_buyer_offer: Offer | null;
  created_at: string;
  updated_at: string;
  last_activity: string;
  last_direction: "in" | "out" | null;
  open_drafts: number;
  item: Item | null;
  messages?: Message[];
  drafts?: Draft[];
};

export type Status = {
  email_configured: boolean;
  email: string | null;
  llm_available: boolean;
  model: string;
  paused: boolean;
  sender: { org: string; name: string; signature: string };
  sent_today: number;
  daily_cap: number;
  watcher: { last_check: string | null; last_error: string | null; processed: number };
};

export class ApiError extends Error {
  details: string[];
  constructor(message: string, details: string[] = []) {
    super(message);
    this.details = details;
  }
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, ...rest } = init ?? {};
  const res = await fetch(`/api${path}`, {
    ...rest,
    headers: json !== undefined ? { "Content-Type": "application/json", ...rest.headers } : rest.headers,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
    cache: "no-store",
  });
  if (!res.ok) {
    const generic = tr("שגיאה {status}", { status: res.status });
    let message = generic;
    let details: string[] = [];
    try {
      const data = await res.json();
      const d = data.detail;
      if (typeof d === "string") message = tr(d);
      else if (d?.errors) {
        message = tr("יש שגיאות שצריך לתקן");
        details = d.errors.map((e: string) => tr(e));
      }
    } catch {
      /* not JSON */
    }
    if (res.status >= 500 && message === generic) message = tr("שרת ה-API לא זמין. ודאו שהוא רץ (ראו README).");
    throw new ApiError(message, details);
  }
  return res.json() as Promise<T>;
}

export async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  return api<T>(path, { method: "POST", body: form });
}

/** Fetch on mount, with reload and optional polling. */
export function useApi<T>(path: string | null, pollMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    if (!path) return;
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    // Syncing with an external system (the API) is what this effect is for.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    reload();
    if (!pollMs) return;
    const t = setInterval(reload, pollMs);
    return () => clearInterval(t);
  }, [reload, pollMs]);

  return { data, error, loading, reload, setData };
}
