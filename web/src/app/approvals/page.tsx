"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Inbox, Send, X, Clock, Mail, ExternalLink, ShieldAlert } from "lucide-react";
import { toast } from "sonner";

import { EmptyState, PageHeader } from "@/components/app-shell";
import { Tone } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { tr } from "@/lib/i18n";
import { api, useApi, type Draft } from "@/lib/api";
import { ACTION_LABEL, money, offerText, relTime } from "@/lib/format";

function DraftCard({ draft, queued, onDone }: { draft: Draft; queued?: boolean; onDone: () => void }) {
  const [body, setBody] = useState(draft.body);
  const [busy, setBusy] = useState(false);
  const n = draft.negotiation!;
  const item = n.item;
  const aboveTarget = draft.offer && item && draft.offer.unit_price > item.target_price;

  async function act(kind: "approve" | "reject") {
    setBusy(true);
    try {
      if (kind === "approve") {
        const r = await api<{ sent: boolean }>(`/drafts/${draft.id}/approve`, { method: "POST", json: { body } });
        toast.success(r.sent ? tr("נשלח אל {supplier_name}", { supplier_name: n.supplier_name }) : tr("לא נשלח"));
      } else {
        await api(`/drafts/${draft.id}/reject`, { method: "POST" });
        toast(tr("הטיוטה נדחתה. המשא ומתן עבר ל'דורש טיפול'."));
      }
      onDone();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 border-b">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{ACTION_LABEL[draft.action] ?? draft.action}</span>
            <span className="text-muted-foreground">{tr("אל")}</span>
            <span className="font-medium">{n.supplier_name}</span>
            <span className="font-mono text-xs text-muted-foreground" dir="ltr">
              {n.supplier_email}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Link href={`/negotiations/${n.id}`} className="inline-flex items-center gap-1 hover:text-foreground">
              {n.tag} <ExternalLink className="size-3" />
            </Link>
            <span>·</span>
            <span className="font-mono">{n.sku}</span>
            <span>·</span>
            <span>{tr("סבב")} {n.round}</span>
            <span>·</span>
            <span>{relTime(draft.created_at)}</span>
          </div>
        </div>
        <Tone tone={queued ? "info" : "warning"}>
          {queued ? <Clock className="size-3" /> : <ShieldAlert className="size-3" />}
          {tr(draft.reason) || tr("ממתין")}
        </Tone>
      </CardHeader>
      <CardContent className="grid gap-5 pt-4 lg:grid-cols-3">
        <div className="space-y-3 lg:col-span-2">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Mail className="size-3.5" />
            <span dir="ltr" className="truncate">
              {draft.subject}
            </span>
          </div>
          <Textarea
            dir="ltr"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={8}
            className="font-[system-ui] text-sm leading-relaxed"
          />
        </div>
        <div className="space-y-3">
          {draft.offer && (
            <div className="rounded-xl bg-muted/60 p-4">
              <div className="text-xs text-muted-foreground">{tr("התנאים במייל")}</div>
              <div className="mt-1 font-mono text-lg font-semibold tabular-nums">{money(draft.offer.unit_price)}</div>
              <div className="text-sm">{draft.offer.lead_time_days} {tr("ימי אספקה")}</div>
              {item && (
                <div className="mt-3 space-y-1 border-t pt-3 text-xs">
                  <Row label={tr("מחיר מטרה")} value={money(item.target_price)} />
                  <Row label={tr("קו אדום")} value={money(item.red_line_price)} />
                  <Row label={tr("זמן אספקה מטרה")} value={tr("{target_lead_time_days} ימים", { target_lead_time_days: item.target_lead_time_days })} />
                  <Row label={tr("שווי ההזמנה")} value={money(draft.offer.unit_price * item.quantity)} />
                  {aboveTarget && <div className="pt-1 font-medium text-[oklch(0.45_0.12_60)]">{tr("מעל מחיר המטרה")}</div>}
                </div>
              )}
            </div>
          )}
          {n.last_supplier_offer && (
            <div className="text-xs text-muted-foreground">{tr("הצעה אחרונה של הספק:")} {offerText(n.last_supplier_offer)}</div>
          )}
          <div className="flex gap-2">
            <Button onClick={() => act("approve")} disabled={busy} className="flex-1">
              <Send className="size-4" />
              {queued ? tr("שלח עכשיו") : tr("אשר ושלח")}
            </Button>
            <Button variant="outline" onClick={() => act("reject")} disabled={busy}>
              <X className="size-4" />
              {tr("דחה")}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-mono tabular-nums">{value}</span>
    </div>
  );
}

export default function ApprovalsPage() {
  const pending = useApi<Draft[]>("/drafts?status=pending_approval", 20000);
  const queued = useApi<Draft[]>("/drafts?status=queued", 20000);
  const reloadPending = pending.reload;
  const reloadQueued = queued.reload;

  useEffect(() => {
    const h = () => {
      reloadPending();
      reloadQueued();
    };
    window.addEventListener("negotia:refresh", h);
    return () => window.removeEventListener("negotia:refresh", h);
  }, [reloadPending, reloadQueued]);

  const done = () => {
    reloadPending();
    reloadQueued();
  };

  return (
    <>
      <PageHeader
        title={tr("ממתין לאישור")}
        description={tr("מיילים שהסוכן הכין ולא שולחים בלי אישור שלכם: מייל ראשון לספק, סגירת עסקה, הצעה מעל מחיר המטרה ופרישה")}
      />
      <div className="space-y-6 p-8">
        {pending.loading ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : pending.data?.length ? (
          pending.data.map((d) => <DraftCard key={d.id} draft={d} onDone={done} />)
        ) : (
          <EmptyState
            icon={Inbox}
            title={tr("אין מיילים שממתינים לאישור")}
            description={tr("כשהסוכן יכין מייל שדורש החלטה שלכם, הוא יופיע כאן.")}
          />
        )}

        {!!queued.data?.length && (
          <div className="space-y-4">
            <div>
              <h2 className="text-lg font-semibold">{tr("בתור לשליחה אוטומטית")}</h2>
              <p className="text-sm text-muted-foreground">
                {tr("מותר לשלוח אותם לבד, אבל אחד מבלמי הבטיחות מעכב אותם. הם יישלחו בבדיקה הבאה של תיבת הדואר.")}
              </p>
            </div>
            {queued.data.map((d) => (
              <DraftCard key={d.id} draft={d} queued onDone={done} />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
