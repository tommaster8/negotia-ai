"use client";

import Link from "next/link";
import { useEffect } from "react";
import {
  ArrowDownLeft,
  ArrowUpLeft,
  Inbox,
  Handshake,
  AlertTriangle,
  CheckCircle2,
  PiggyBank,
  Package,
  Building2,
  Check,
  ChevronLeft,
} from "lucide-react";

import { PageHeader } from "@/components/app-shell";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi, type Draft, type Message, type Negotiation } from "@/lib/api";
import { ACTION_LABEL, money, offerText, relTime } from "@/lib/format";
import { cn } from "@/lib/utils";

type Dashboard = {
  counts: Record<string, number>;
  spend: number;
  savings_vs_market: number;
  recent: Message[];
};

function Stat({
  label,
  value,
  icon: Icon,
  href,
  emphasis,
}: {
  label: string;
  value: React.ReactNode;
  icon: React.ComponentType<{ className?: string }>;
  href?: string;
  emphasis?: boolean;
}) {
  const body = (
    <Card className={cn("transition-shadow", href && "hover:shadow-md", emphasis && "ring-2 ring-primary/30")}>
      <CardContent className="flex items-start justify-between gap-3">
        <div>
          <div className="text-sm text-muted-foreground">{label}</div>
          <div className="mt-1 font-mono text-3xl font-semibold tabular-nums tracking-tight">{value}</div>
        </div>
        <div className="flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
          <Icon className="size-4" />
        </div>
      </CardContent>
    </Card>
  );
  return href ? <Link href={href}>{body}</Link> : body;
}

function Onboarding({ items, suppliers }: { items: number; suppliers: number }) {
  const steps = [
    { done: items > 0, title: "ייבוא פריטים", text: "קובץ Excel או CSV עם מק\"טים, כמויות, מחיר שוק ותאריך גג.", href: "/items", icon: Package },
    { done: suppliers > 0, title: "הוספת ספקים", text: "ידנית, מקובץ, או בחיפוש אוטומטי באינטרנט לפי מק\"ט.", href: "/suppliers", icon: Building2 },
    { done: false, title: "פתיחת משא ומתן", text: "בוחרים פריט וספקים, והסוכן שולח בקשת הצעת מחיר.", href: "/negotiations", icon: Handshake },
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>מתחילים לעבוד</CardTitle>
        <CardDescription>המערכת עובדת רק עם נתונים אמיתיים. שלושה צעדים והסוכן מתחיל לנהל משא ומתן.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3 md:grid-cols-3">
        {steps.map((s, i) => (
          <Link
            key={s.title}
            href={s.href}
            className="group flex gap-3 rounded-xl border p-4 transition-colors hover:border-primary/40 hover:bg-accent/40"
          >
            <div
              className={cn(
                "flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
                s.done ? "bg-success text-white" : "bg-muted text-muted-foreground",
              )}
            >
              {s.done ? <Check className="size-4" /> : i + 1}
            </div>
            <div>
              <div className="font-medium">{s.title}</div>
              <p className="mt-0.5 text-sm text-muted-foreground">{s.text}</p>
            </div>
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const { data, reload } = useApi<Dashboard>("/dashboard", 20000);
  const { data: pending, reload: reloadPending } = useApi<Draft[]>("/drafts?status=pending_approval", 20000);
  const { data: attention, reload: reloadAttention } = useApi<Negotiation[]>("/negotiations?status=needs_attention", 20000);

  useEffect(() => {
    const h = () => {
      reload();
      reloadPending();
      reloadAttention();
    };
    window.addEventListener("negotia:refresh", h);
    return () => window.removeEventListener("negotia:refresh", h);
  }, [reload, reloadPending, reloadAttention]);

  const c = data?.counts;
  const needsSetup = c && (c.items === 0 || c.suppliers === 0);
  const todo = (pending?.length ?? 0) + (attention?.length ?? 0);

  return (
    <>
      <PageHeader title="לוח בקרה" description="מה קורה עכשיו במשאים ומתנים מול הספקים" />
      <div className="space-y-6 p-8">
        {needsSetup && <Onboarding items={c.items} suppliers={c.suppliers} />}

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {!c ? (
            Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[104px] rounded-xl" />)
          ) : (
            <>
              <Stat label="ממתין לאישור שלכם" value={c.pending_approval} icon={Inbox} href="/approvals" emphasis={c.pending_approval > 0} />
              <Stat label="משאים ומתנים פעילים" value={c.active} icon={Handshake} href="/negotiations" />
              <Stat label="דורש טיפול" value={c.needs_attention} icon={AlertTriangle} href="/negotiations?status=needs_attention" />
              <Stat label="עסקאות שנסגרו" value={c.deals} icon={CheckCircle2} href="/negotiations?status=deal" />
              <Stat label="חיסכון מול מחיר שוק" value={money(data.savings_vs_market, { compact: true })} icon={PiggyBank} />
            </>
          )}
        </div>

        <div className="grid gap-6 lg:grid-cols-5">
          <Card className="lg:col-span-3">
            <CardHeader>
              <CardTitle>מחכה לכם</CardTitle>
              <CardDescription>
                {todo ? `${todo} פריטים דורשים החלטה של קניין` : "אין כרגע שום דבר שמחכה לכם"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {pending?.slice(0, 5).map((d) => (
                <Link
                  key={`d${d.id}`}
                  href="/approvals"
                  className="flex items-center gap-3 rounded-lg border p-3 transition-colors hover:bg-accent/40"
                >
                  <Inbox className="size-4 text-primary" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">
                      {ACTION_LABEL[d.action] ?? d.action} · {d.negotiation?.supplier_name}
                    </div>
                    <div className="truncate text-xs text-muted-foreground">
                      {d.negotiation?.sku} · {d.reason}
                    </div>
                  </div>
                  {d.offer && <span className="font-mono text-xs tabular-nums">{offerText(d.offer)}</span>}
                  <ChevronLeft className="size-4 text-muted-foreground" />
                </Link>
              ))}
              {attention?.map((n) => (
                <Link
                  key={`n${n.id}`}
                  href={`/negotiations/${n.id}`}
                  className="flex items-center gap-3 rounded-lg border border-warning/40 bg-warning/5 p-3 transition-colors hover:bg-warning/10"
                >
                  <AlertTriangle className="size-4 text-warning" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">
                      {n.tag} · {n.supplier_name}
                    </div>
                    <div className="truncate text-xs text-muted-foreground">{n.note}</div>
                  </div>
                  <ChevronLeft className="size-4 text-muted-foreground" />
                </Link>
              ))}
              {todo === 0 && (
                <div className="flex items-center gap-2 rounded-lg bg-muted/50 p-4 text-sm text-muted-foreground">
                  <CheckCircle2 className="size-4 text-success" />
                  הכול מטופל. הסוכן ממשיך לעבוד לבד בתוך הגבולות שהגדרתם.
                </div>
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>פעילות אחרונה</CardTitle>
              <CardDescription>מיילים שנשלחו והתקבלו</CardDescription>
            </CardHeader>
            <CardContent>
              {!data?.recent.length ? (
                <p className="text-sm text-muted-foreground">עוד אין פעילות.</p>
              ) : (
                <ol className="relative space-y-4 border-s ps-5">
                  {data.recent.map((m) => (
                    <li key={m.id} className="relative">
                      <span
                        className={cn(
                          "absolute -start-[27px] top-0.5 flex size-4 items-center justify-center rounded-full ring-4 ring-card",
                          m.direction === "in" ? "bg-series-supplier" : "bg-series-buyer",
                        )}
                      >
                        {m.direction === "in" ? (
                          <ArrowDownLeft className="size-2.5 text-white" />
                        ) : (
                          <ArrowUpLeft className="size-2.5 text-white" />
                        )}
                      </span>
                      <Link href={`/negotiations/${m.negotiation_id}`} className="block hover:underline">
                        <div className="text-sm">
                          <span className="font-medium">{m.direction === "in" ? m.supplier_name : "הסוכן"}</span>{" "}
                          <span className="text-muted-foreground">
                            {m.direction === "in" ? "ענה" : (ACTION_LABEL[m.action] ?? "שלח")}
                          </span>
                          {m.offer && <span className="font-mono text-xs"> · {offerText(m.offer)}</span>}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          {m.tag} · {relTime(m.created_at)}
                          {m.auto ? " · אוטומטי" : ""}
                        </div>
                      </Link>
                    </li>
                  ))}
                </ol>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
