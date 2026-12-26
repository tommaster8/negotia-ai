"use client";

import { useMemo, useState } from "react";
import { Bot, Building2, Check, MessagesSquare, ShieldAlert } from "lucide-react";
import { toast } from "sonner";

import { Tone } from "@/components/status-badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { localized, tr, panelSide } from "@/lib/i18n";
import { api, type Item, type Offer } from "@/lib/api";
import { ACTION_LABEL, money, offerText } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Scenario = {
  index: number;
  buyer: string;
  persona: string;
  seed: number;
  sku: string;
  description: string;
  suppliers: number;
  deal: boolean;
  supplier: string | null;
  offer: Offer | null;
  met_both: boolean;
};

type Turn = { round: number; speaker: string; action: string; message: string; offer: Offer | null; cites: Offer | null; alternatives?: Offer[] };
type Thread = {
  supplier_id: string;
  supplier_name: string;
  country: string;
  persona: string;
  deal: boolean;
  ended_by: string;
  rounds: number;
  final_offer: Offer | null;
  score: number | null;
  recommended: boolean;
  turns: Turn[];
};
type Detail = { buyer: string; persona: string; seed: number; item: Item; explanation: string; negotiations: Thread[] };

const ENDED_BY: Record<string, string> = localized({
  "buyer accepted": "הסוכן קיבל את הצעת הספק",
  "supplier accepted": "הספק קיבל את הצעת הסוכן",
  "buyer walked away": "הסוכן פרש",
  "supplier walked away": "הספק פרש",
  "out of rounds": "נגמרו הסבבים",
});

function Filter({ label, value, onChange, options }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div className="min-w-40 flex-1 space-y-1.5">
      <Label>{label}</Label>
      <Select items={options} value={value} onValueChange={(v) => onChange(v as string)}>
        <SelectTrigger className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function ThreadView({ thread }: { thread: Thread }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-muted/60 p-3 text-xs">
        <span>{thread.deal ? tr("עסקה: {v0}", { v0: offerText(thread.final_offer) }) : tr("בלי עסקה")}</span>
        <span className="text-muted-foreground">{ENDED_BY[thread.ended_by] ?? thread.ended_by}</span>
        <span className="text-muted-foreground">{thread.rounds} {tr("סבבים@lower")}</span>
        {thread.score != null && <span className="text-muted-foreground">{tr("ציון")} {thread.score.toFixed(2)}</span>}
      </div>
      {thread.turns.map((t, i) => {
        if (t.speaker === "system")
          return (
            <div key={i} className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/5 p-2.5 text-xs">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
              <span dir="ltr">{t.message}</span>
            </div>
          );
        const ours = t.speaker === "buyer";
        return (
          <div key={i} className={cn("flex gap-3", ours ? "" : "flex-row-reverse")}>
            <div
              className={cn(
                "flex size-8 shrink-0 items-center justify-center rounded-full",
                ours ? "bg-peach text-foreground" : "bg-series-supplier/15 text-series-supplier",
              )}
            >
              {ours ? <Bot className="size-4" /> : <Building2 className="size-4" />}
            </div>
            <div className={cn("max-w-[85%] space-y-1", ours ? "" : "text-end")}>
              <div className={cn("flex flex-wrap items-center gap-2 text-xs text-muted-foreground", ours ? "" : "justify-end")}>
                <span className="font-medium text-foreground">{ours ? tr("הסוכן") : thread.supplier_name}</span>
                <span>{tr("סבב")} {t.round}</span>
                <Tone tone={ours ? "info" : "muted"}>{ACTION_LABEL[t.action] ?? t.action}</Tone>
                {t.offer && <span className="font-mono">{offerText(t.offer)}</span>}
                {t.cites && <Tone tone="warning">{tr("ציין הצעה מתחרה:")} {offerText(t.cites)}</Tone>}
                {t.alternatives?.map((a, j) => (
                  <Tone key={j} tone="info">
                    {tr("חבילה חלופית:")} {offerText(a)}
                  </Tone>
                ))}
              </div>
              <div
                dir="ltr"
                className={cn(
                  "whitespace-pre-wrap rounded-2xl px-4 py-3 text-start text-sm leading-relaxed",
                  ours ? "rounded-ss-sm bg-series-buyer/8 ring-1 ring-series-buyer/15" : "rounded-se-sm bg-muted",
                )}
              >
                {t.message}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Conversations({ scenarios, buyerLabel, personaLabel }: {
  scenarios: Scenario[];
  buyerLabel: Record<string, string>;
  personaLabel: Record<string, string>;
}) {
  const [buyer, setBuyer] = useState("all");
  const [persona, setPersona] = useState("all");
  const [sku, setSku] = useState("all");
  const [outcome, setOutcome] = useState("all");
  const [open, setOpen] = useState<Scenario | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);

  const distinct = (key: "buyer" | "persona" | "sku") => [...new Set(scenarios.map((s) => s[key]))];
  const all = { value: "all", label: tr("הכול") };
  const persLabel = (p: string) => personaLabel[p] ?? (p === "market" ? tr("לפי הקובץ") : p);

  const shown = useMemo(
    () =>
      scenarios.filter(
        (s) =>
          (buyer === "all" || s.buyer === buyer) &&
          (persona === "all" || s.persona === persona) &&
          (sku === "all" || s.sku === sku) &&
          (outcome === "all" ||
            (outcome === "met" && s.met_both) ||
            (outcome === "missed" && s.deal && !s.met_both) ||
            (outcome === "none" && !s.deal)),
      ),
    [scenarios, buyer, persona, sku, outcome],
  );

  async function show(s: Scenario) {
    setOpen(s);
    setDetail(null);
    try {
      setDetail(await api<Detail>(`/research/scenario/${s.index}`));
    } catch (e) {
      toast.error((e as Error).message);
      setOpen(null);
    }
  }

  const first = detail?.negotiations.find((n) => n.recommended) ?? detail?.negotiations[0];

  return (
    <Card className="overflow-hidden">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <MessagesSquare className="size-4" />
          {tr("ההתכתבויות")}
        </CardTitle>
        <CardDescription>
          {tr("לחצו על שורה כדי לראות את ההתכתבות עם כל ספק. הניסוח בסימולציה נבנה בקוד לפי מה שקרה בשיחה, בלי Claude: המספרים הם ההחלטות האמיתיות של הסוכן והספק המדומה, והנימוקים של הספקים בדויים.")}
        </CardDescription>
        <div className="flex flex-wrap gap-3 pt-2">
          <Filter label={tr("סוכן")} value={buyer} onChange={setBuyer}
            options={[all, ...distinct("buyer").map((v) => ({ value: v, label: buyerLabel[v] ?? v }))]} />
          <Filter label={tr("פרופיל ספק")} value={persona} onChange={setPersona}
            options={[all, ...distinct("persona").map((v) => ({ value: v, label: persLabel(v) }))]} />
          <Filter label={tr("פריט")} value={sku} onChange={setSku}
            options={[all, ...distinct("sku").map((v) => ({ value: v, label: v }))]} />
          <Filter label={tr("תוצאה")} value={outcome} onChange={setOutcome}
            options={[all, { value: "met", label: tr("עמד בשניהם") }, { value: "missed", label: tr("עסקה בלי לעמוד ביעד") }, { value: "none", label: tr("בלי עסקה") }]} />
        </div>
      </CardHeader>
      <CardContent className="p-0">
        <div className="px-6 pb-2 text-xs text-muted-foreground">{shown.length} {tr("תרחישים@lower")}</div>
        <div className="max-h-96 overflow-y-auto">
          <Table>
            <TableHeader>
              <TableRow className="bg-muted/40">
                <TableHead>{tr("פריט")}</TableHead>
                <TableHead>{tr("סוכן")}</TableHead>
                <TableHead>{tr("פרופיל ספק")}</TableHead>
                <TableHead className="text-center">{tr("חזרה")}</TableHead>
                <TableHead>{tr("ספק מומלץ")}</TableHead>
                <TableHead>{tr("תנאים")}</TableHead>
                <TableHead>{tr("תוצאה")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((s) => (
                <TableRow key={s.index} className="cursor-pointer" onClick={() => show(s)}>
                  <TableCell className="font-mono text-xs">{s.sku}</TableCell>
                  <TableCell>{buyerLabel[s.buyer] ?? s.buyer}</TableCell>
                  <TableCell>{persLabel(s.persona)}</TableCell>
                  <TableCell className="text-center tabular-nums">{s.seed + 1}</TableCell>
                  <TableCell>{s.supplier ?? "—"}</TableCell>
                  <TableCell className="font-mono text-xs">{offerText(s.offer)}</TableCell>
                  <TableCell>
                    {s.met_both ? <Tone tone="success">{tr("עמד בשניהם")}</Tone> : s.deal ? <Tone tone="info">{tr("עסקה")}</Tone> : <Tone tone="muted">{tr("בלי עסקה")}</Tone>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CardContent>

      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent side={panelSide()} className="overflow-y-auto data-[side=left]:w-full data-[side=left]:sm:max-w-3xl data-[side=right]:w-full data-[side=right]:sm:max-w-3xl">
          <SheetHeader>
            <SheetTitle>
              {open?.sku} · {open && (buyerLabel[open.buyer] ?? open.buyer)}
            </SheetTitle>
            <SheetDescription>
              {open?.description} {tr("· פרופיל")} {open && persLabel(open.persona)} {tr("· חזרה")} {open && open.seed + 1}
            </SheetDescription>
          </SheetHeader>
          {!detail ? (
            <div className="p-4 text-sm text-muted-foreground">{tr("טוען...")}</div>
          ) : (
            <div className="space-y-5 px-4 pb-6">
              <div className="grid grid-cols-2 gap-2 rounded-lg border p-3 text-xs sm:grid-cols-4">
                <div><div className="text-muted-foreground">{tr("מחיר מטרה")}</div><div className="font-mono">{money(detail.item.target_price)}</div></div>
                <div><div className="text-muted-foreground">{tr("קו אדום")}</div><div className="font-mono">{money(detail.item.red_line_price)}</div></div>
                <div><div className="text-muted-foreground">{tr("זמן מטרה")}</div><div>{detail.item.target_lead_time_days} {tr("ימים")}</div></div>
                <div><div className="text-muted-foreground">{tr("תאריך גג")}</div><div>{detail.item.need_by_days} {tr("ימים")}</div></div>
              </div>
              <div className="space-y-1 rounded-lg bg-muted/60 p-3 text-sm">
                {detail.explanation.split("\n").map((line, i) => <p key={i}>{tr(line)}</p>)}
              </div>
              {first ? (
                <Tabs key={open?.index} defaultValue={first.supplier_id}>
                  <TabsList className="h-auto flex-wrap">
                    {detail.negotiations.map((n) => (
                      <TabsTrigger key={n.supplier_id} value={n.supplier_id}>
                        {n.recommended && <Check className="size-3.5" />}
                        {n.supplier_name}
                      </TabsTrigger>
                    ))}
                  </TabsList>
                  {detail.negotiations.map((n) => (
                    <TabsContent key={n.supplier_id} value={n.supplier_id} className="pt-3">
                      <ThreadView thread={n} />
                    </TabsContent>
                  ))}
                </Tabs>
              ) : (
                <p className="text-sm text-muted-foreground">{tr("אין ספקים שעברו את הסינון לפריט הזה.")}</p>
              )}
            </div>
          )}
        </SheetContent>
      </Sheet>
    </Card>
  );
}
