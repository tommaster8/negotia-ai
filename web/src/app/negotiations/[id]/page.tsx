"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { ArrowRight, Bot, Building2, FileText, Inbox, Mail, XCircle, Play, AlertTriangle, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/app-shell";
import { OfferChart } from "@/components/offer-chart";
import { StatusBadge, Tone } from "@/components/status-badge";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { tr } from "@/lib/i18n";
import { api, useApi, type Negotiation } from "@/lib/api";
import { ACTION_LABEL, CATEGORY_LABEL, dateTime, money, offerText } from "@/lib/format";
import { cn } from "@/lib/utils";

function Fact({ label, value, mono }: { label: string; value: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1.5 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className={cn("text-end", mono && "font-mono tabular-nums")}>{value}</span>
    </div>
  );
}

function AttentionForm({ n, onDone }: { n: Negotiation; onDone: () => void }) {
  const [price, setPrice] = useState(String(n.last_supplier_offer?.unit_price ?? ""));
  const [lead, setLead] = useState(String(n.last_supplier_offer?.lead_time_days ?? ""));
  const [busy, setBusy] = useState(false);
  const lastIn = [...(n.messages ?? [])].reverse().find((m) => m.direction === "in");
  const ex = lastIn?.extraction as Record<string, unknown> | null | undefined;

  async function go() {
    setBusy(true);
    try {
      await api(`/negotiations/${n.id}/continue`, {
        method: "POST",
        json: { unit_price: Number(price), lead_time_days: Number(lead) },
      });
      toast.success(tr("הסוכן חישב תגובה. בדקו בעמוד האישורים אם היא ממתינה לכם."));
      onDone();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="border-warning/50 bg-warning/5">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <AlertTriangle className="size-4 text-warning" />
          {tr("הסוכן עצר וממתין להחלטה שלכם")}
        </CardTitle>
        <CardDescription>{tr(n.note)}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {ex && (
          <div className="rounded-lg bg-card p-3 text-xs">
            <div className="mb-1 font-medium">{tr("מה הסוכן הבין מהמייל")}</div>
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-muted-foreground">
              <span>{tr("סוג:")} {ACTION_LABEL[String(ex.action)] ?? String(ex.action)}</span>
              <span>{tr("ביטחון:")} {String(ex.confidence)}</span>
              {ex.unit_price != null && (
                <span>
                  {tr("מחיר:")} {String(ex.unit_price)} {String(ex.currency ?? "")}
                </span>
              )}
              {ex.lead_time_days != null && <span>{tr("אספקה:")} {String(ex.lead_time_days)} {tr("ימים")}</span>}
            </div>
            {ex.question ? <div className="mt-2">{tr("שאלת הספק:")} {String(ex.question)}</div> : null}
          </div>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label>{tr("מחיר ליחידה (USD)")}</Label>
            <Input dir="ltr" type="number" step="0.0001" value={price} onChange={(e) => setPrice(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label>{tr("זמן אספקה (ימים)")}</Label>
            <Input dir="ltr" type="number" value={lead} onChange={(e) => setLead(e.target.value)} />
          </div>
        </div>
        <Button onClick={go} disabled={busy || !Number(price) || !Number(lead)} className="w-full">
          <Play className="size-4" />
          {tr("המשך משא ומתן עם ההצעה הזו")}
        </Button>
      </CardContent>
    </Card>
  );
}

export default function NegotiationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: n, reload, error } = useApi<Negotiation>(`/negotiations/${id}`, 20000);

  useEffect(() => {
    window.addEventListener("negotia:refresh", reload);
    return () => window.removeEventListener("negotia:refresh", reload);
  }, [reload]);

  async function closeIt() {
    try {
      await api(`/negotiations/${id}/close`, { method: "POST" });
      toast(tr("המשא ומתן נסגר"));
      reload();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  if (error) return <div className="p-8 text-destructive">{error}</div>;
  if (!n)
    return (
      <div className="space-y-4 p-8">
        <Skeleton className="h-20 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );

  const item = n.item;
  const open = n.status === "active" || n.status === "needs_attention";

  return (
    <>
      <PageHeader
        title={`${n.tag} · ${n.supplier_name}`}
        description={item ? tr("{sku} · {description} · {v2} יחידות", { sku: item.sku, description: item.description, v2: item.quantity.toLocaleString() }) : n.sku}
        actions={
          <>
            <Link href="/negotiations" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
              <ArrowRight className="size-4 ltr:rotate-180" />
              {tr("כל המשאים והמתנים")}
            </Link>
            <StatusBadge status={n.status} className="text-sm" />
            <Button variant="outline" size="sm" render={<Link href={`/negotiations/${n.id}/report`} />} nativeButton={false}>
              <FileText className="size-4" />
              {tr("ייצוא פרוטוקול")}
            </Button>
            {open && (
              <AlertDialog>
                <AlertDialogTrigger render={<Button variant="outline" size="sm" />}>
                  <XCircle className="size-4" />
                  {tr("סגור@action")}
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>{tr("לסגור את המשא ומתן?")}</AlertDialogTitle>
                    <AlertDialogDescription>
                      {tr("טיוטות פתוחות יבוטלו והסוכן יפסיק לענות לספק הזה. לא יישלח לספק מייל על הסגירה.")}
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>{tr("ביטול")}</AlertDialogCancel>
                    <AlertDialogAction onClick={closeIt}>{tr("סגור משא ומתן")}</AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            )}
          </>
        }
      />

      <div className="grid gap-6 p-8 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          {n.drafts && n.drafts.length > 0 && (
            <Link
              href="/approvals"
              className="flex items-center gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4 text-sm transition-colors hover:bg-primary/10"
            >
              <Inbox className="size-4 text-primary-ink" />
              <span className="flex-1">
                {tr("יש")} {n.drafts.length} {tr("טיוטות פתוחות במשא ומתן הזה (")}{n.drafts.map((d) => tr(d.reason) || ACTION_LABEL[d.action]).join(", ")})
              </span>
              <span className="font-medium text-primary-ink">{tr("לאישורים ←")}</span>
            </Link>
          )}

          {n.status === "needs_attention" && <AttentionForm n={n} onDone={reload} />}

          {item && (
            <Card>
              <CardHeader>
                <CardTitle>{tr("מהלך ההצעות")}</CardTitle>
                <CardDescription>{tr("מחיר ליחידה בכל הודעה, מול מחיר המטרה והקו האדום")}</CardDescription>
              </CardHeader>
              <CardContent>
                <OfferChart messages={n.messages ?? []} item={item} />
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>{tr("שרשור המיילים")}</CardTitle>
              <CardDescription dir="ltr" className="font-mono rtl:text-end">
                {n.supplier_email}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {(n.messages ?? []).map((m) => {
                const ours = m.direction === "out";
                return (
                  <div key={m.id} className={cn("flex gap-3", ours ? "" : "flex-row-reverse")}>
                    <div
                      className={cn(
                        "flex size-8 shrink-0 items-center justify-center rounded-full",
                        ours ? "bg-peach text-foreground" : "bg-series-supplier/15 text-series-supplier",
                      )}
                    >
                      {ours ? <Bot className="size-4" /> : <Building2 className="size-4" />}
                    </div>
                    <div className={cn("max-w-[80%] space-y-1", ours ? "" : "items-end text-end")}>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span className="font-medium text-foreground">{ours ? tr("הסוכן") : n.supplier_name}</span>
                        <span>{dateTime(m.created_at)}</span>
                        {m.action && <Tone tone={ours ? "info" : "muted"}>{ACTION_LABEL[m.action] ?? m.action}</Tone>}
                        {ours && m.auto ? (
                          <Tone tone="muted">
                            <Sparkles className="size-3" />
                            {tr("נשלח אוטומטית")}
                          </Tone>
                        ) : null}
                        {m.offer && <span className="font-mono">{offerText(m.offer)}</span>}
                      </div>
                      <div
                        dir="ltr"
                        className={cn(
                          "whitespace-pre-wrap rounded-2xl px-4 py-3 text-start text-sm leading-relaxed",
                          ours ? "rounded-ss-sm bg-series-buyer/8 ring-1 ring-series-buyer/15" : "rounded-se-sm bg-muted",
                        )}
                      >
                        {m.body}
                      </div>
                    </div>
                  </div>
                );
              })}
              {!n.messages?.length && (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Mail className="size-4" />
                  {tr("עוד לא נשלחו מיילים. בקשת הצעת המחיר ממתינה לאישור.")}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-6">
          {item && (
            <Card>
              <CardHeader>
                <CardTitle>{tr("הפריט והגבולות")}</CardTitle>
              </CardHeader>
              <CardContent className="divide-y">
                <Fact label={tr("מק״ט")} value={item.sku} mono />
                <Fact label={tr("קטגוריה")} value={CATEGORY_LABEL[item.category] ?? item.category} />
                <Fact label={tr("כמות")} value={item.quantity.toLocaleString()} mono />
                <Fact label={tr("מחיר שוק ממוצע")} value={money(item.avg_price)} mono />
                <Fact label={tr("מחיר מטרה")} value={money(item.target_price)} mono />
                <Fact label={tr("קו אדום")} value={money(item.red_line_price)} mono />
                <Fact label={tr("זמן אספקה מטרה")} value={tr("{target_lead_time_days} ימים", { target_lead_time_days: item.target_lead_time_days })} />
                <Fact label={tr("עד תאריך הגג")} value={tr("{days_left} ימים", { days_left: item.days_left })} />
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader>
              <CardTitle>{tr("מצב המשא ומתן")}</CardTitle>
            </CardHeader>
            <CardContent className="divide-y">
              <Fact label={tr("סבב")} value={n.round} mono />
              <Fact label={tr("הצעת הספק האחרונה")} value={offerText(n.last_supplier_offer)} mono />
              <Fact label={tr("ההצעה האחרונה שלנו")} value={offerText(n.last_buyer_offer)} mono />
              <Fact label={tr("נפתח")} value={dateTime(n.created_at)} />
              {n.note && <Fact label={tr("הערה")} value={tr(n.note)} />}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
