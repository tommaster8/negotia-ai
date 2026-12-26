"use client";

import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { getDir, tr } from "@/lib/i18n";
import type { Item, Message } from "@/lib/api";
import { money } from "@/lib/format";

type Point = { step: number; buyer?: number; supplier?: number; lead?: number; who: string };

/** Unit price offers over the course of the negotiation, with the target and the red line. */
export function OfferChart({ messages, item }: { messages: Message[]; item: Item }) {
  const points: Point[] = messages
    .filter((m) => m.offer)
    .map((m, i) => ({
      step: i + 1,
      who: m.direction === "in" ? tr("ספק") : tr("אנחנו"),
      lead: m.offer!.lead_time_days,
      ...(m.direction === "in" ? { supplier: m.offer!.unit_price } : { buyer: m.offer!.unit_price }),
    }));

  if (points.length === 0) {
    return <div className="flex h-56 items-center justify-center text-sm text-muted-foreground">{tr("עוד אין הצעות מחיר")}</div>;
  }

  const prices = points.flatMap((p) => [p.buyer, p.supplier]).filter((v): v is number => v !== undefined);
  const lo = Math.min(...prices, item.target_price) * 0.95;
  const hi = Math.max(...prices, item.red_line_price) * 1.03;

  return (
    <div dir="ltr">
      <div className="mb-2 flex items-center justify-end gap-4 text-xs text-muted-foreground" dir={getDir()}>
        <Legend color="var(--series-buyer)" label={tr("ההצעות שלנו")} />
        <Legend color="var(--series-supplier)" label={tr("הצעות הספק")} />
        <Legend color="var(--success)" label={tr("מחיר מטרה")} dashed />
        <Legend color="var(--destructive)" label={tr("קו אדום")} dashed />
      </div>
      <ResponsiveContainer width="100%" height={230}>
        <LineChart data={points} margin={{ top: 8, right: 56, left: 8, bottom: 4 }}>
          <CartesianGrid stroke="var(--border)" strokeDasharray="0" vertical={false} />
          <XAxis
            dataKey="step"
            tickLine={false}
            axisLine={{ stroke: "var(--border)" }}
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            tickFormatter={(v) => `#${v}`}
          />
          <YAxis
            domain={[lo, hi]}
            tickLine={false}
            axisLine={false}
            width={64}
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            tickFormatter={(v) => money(v)}
          />
          <ReferenceLine
            y={item.target_price}
            stroke="var(--success)"
            strokeDasharray="4 4"
            label={{ value: tr("יעד"), position: "right", fontSize: 11, fill: "var(--muted-foreground)" }}
          />
          <ReferenceLine
            y={item.red_line_price}
            stroke="var(--destructive)"
            strokeDasharray="4 4"
            label={{ value: tr("קו אדום"), position: "right", fontSize: 11, fill: "var(--muted-foreground)" }}
          />
          <Tooltip
            cursor={{ stroke: "var(--muted-foreground)", strokeWidth: 1 }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as Point;
              const price = p.buyer ?? p.supplier;
              return (
                <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md" dir={getDir()}>
                  <div className="font-medium">
                    {p.who} {tr("· הודעה #")}{p.step}
                  </div>
                  <div className="mt-1 font-mono">{money(price)}</div>
                  <div className="text-muted-foreground">{p.lead} {tr("ימי אספקה")}</div>
                </div>
              );
            }}
          />
          <Line
            dataKey="buyer"
            stroke="var(--series-buyer)"
            strokeWidth={2}
            connectNulls
            dot={{ r: 4, strokeWidth: 2, stroke: "var(--card)", fill: "var(--series-buyer)" }}
            activeDot={{ r: 6 }}
            isAnimationActive={false}
          />
          <Line
            dataKey="supplier"
            stroke="var(--series-supplier)"
            strokeWidth={2}
            connectNulls
            dot={{ r: 4, strokeWidth: 2, stroke: "var(--card)", fill: "var(--series-supplier)" }}
            activeDot={{ r: 6 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

function Legend({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span
        className="inline-block h-0 w-4 border-t-2"
        style={{ borderColor: color, borderStyle: dashed ? "dashed" : "solid" }}
      />
      {label}
    </span>
  );
}
