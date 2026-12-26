"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Handshake, ArrowDownLeft, ArrowUpLeft } from "lucide-react";

import { EmptyState, PageHeader } from "@/components/app-shell";
import { NewNegotiationDialog } from "@/components/new-negotiation-dialog";
import { StatusBadge } from "@/components/status-badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { localized, tr } from "@/lib/i18n";
import { useApi, type Negotiation } from "@/lib/api";
import { money, relTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const FILTERS = localized([
  { value: "all", label: "הכול" },
  { value: "active", label: "פעילים" },
  { value: "needs_attention", label: "דורש טיפול" },
  { value: "deal", label: "עסקאות" },
  { value: "closed", label: "סגורים" },
]);

function VsTarget({ n }: { n: Negotiation }) {
  const o = n.last_supplier_offer;
  if (!o || !n.item) return <span className="text-muted-foreground">—</span>;
  const diff = o.unit_price / n.item.target_price - 1;
  return (
    <span className={cn("font-mono text-xs tabular-nums", diff <= 0 ? "text-success" : "text-muted-foreground")}>
      {diff > 0 ? "+" : ""}
      {(diff * 100).toFixed(1)}%
    </span>
  );
}

function NegotiationsTable() {
  const router = useRouter();
  const params = useSearchParams();
  const filter = params.get("status") ?? "all";
  const { data, loading, reload } = useApi<Negotiation[]>("/negotiations", 20000);

  useEffect(() => {
    window.addEventListener("negotia:refresh", reload);
    return () => window.removeEventListener("negotia:refresh", reload);
  }, [reload]);

  const rows = useMemo(() => (data ?? []).filter((n) => filter === "all" || n.status === filter), [data, filter]);
  const count = (s: string) => (data ?? []).filter((n) => s === "all" || n.status === s).length;

  return (
    <>
      <PageHeader
        title={tr("משאים ומתנים")}
        description={tr("כל המשאים והמתנים מול ספקים אמיתיים, במייל")}
        actions={<NewNegotiationDialog onStarted={reload} />}
      />
      <div className="space-y-4 p-8">
        <Tabs value={filter} onValueChange={(v) => router.replace(v === "all" ? "/negotiations" : `/negotiations?status=${v}`)}>
          <TabsList>
            {FILTERS.map((f) => (
              <TabsTrigger key={f.value} value={f.value}>
                {f.label}
                <span className="ms-1.5 rounded-full bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">
                  {count(f.value)}
                </span>
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>

        {loading ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : rows.length === 0 ? (
          <EmptyState
            icon={Handshake}
            title={filter === "all" ? tr("עוד אין משאים ומתנים") : tr("אין משאים ומתנים בסטטוס הזה")}
            description={tr("פותחים משא ומתן חדש: בוחרים פריט וספקים, והסוכן מכין בקשת הצעת מחיר.")}
            action={filter === "all" ? <NewNegotiationDialog onStarted={reload} /> : undefined}
          />
        ) : (
          <Card className="overflow-hidden p-0">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40">
                  <TableHead>{tr("מזהה")}</TableHead>
                  <TableHead>{tr("פריט")}</TableHead>
                  <TableHead>{tr("ספק")}</TableHead>
                  <TableHead>{tr("סטטוס")}</TableHead>
                  <TableHead className="text-center">{tr("סבב")}</TableHead>
                  <TableHead>{tr("הצעת הספק")}</TableHead>
                  <TableHead>{tr("מול יעד")}</TableHead>
                  <TableHead>{tr("ההצעה שלנו")}</TableHead>
                  <TableHead>{tr("פעילות אחרונה")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((n) => (
                  <TableRow key={n.id} className="cursor-pointer" onClick={() => router.push(`/negotiations/${n.id}`)}>
                    <TableCell className="font-mono text-xs">
                      <Link href={`/negotiations/${n.id}`} className="hover:underline">
                        {n.tag}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <div className="font-mono text-xs">{n.sku}</div>
                      <div className="max-w-48 truncate text-xs text-muted-foreground">{n.item?.description}</div>
                    </TableCell>
                    <TableCell className="font-medium">{n.supplier_name}</TableCell>
                    <TableCell>
                      <StatusBadge status={n.status} />
                      {n.open_drafts > 0 && <div className="mt-1 text-xs text-primary-ink">{n.open_drafts} {tr(n.open_drafts === 1 ? "טיוטות פתוחות@one" : "טיוטות פתוחות")}</div>}
                    </TableCell>
                    <TableCell className="text-center tabular-nums">{n.round}</TableCell>
                    <TableCell className="font-mono text-xs tabular-nums">
                      {n.last_supplier_offer ? (
                        <>
                          {money(n.last_supplier_offer.unit_price)}
                          <span className="text-muted-foreground"> · {n.last_supplier_offer.lead_time_days} {tr("י׳")}</span>
                        </>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                    <TableCell>
                      <VsTarget n={n} />
                    </TableCell>
                    <TableCell className="font-mono text-xs tabular-nums">
                      {n.last_buyer_offer ? money(n.last_buyer_offer.unit_price) : "—"}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1">
                        {n.last_direction === "in" ? (
                          <ArrowDownLeft className="size-3 text-series-supplier" />
                        ) : (
                          <ArrowUpLeft className="size-3 text-series-buyer" />
                        )}
                        {relTime(n.last_activity)}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
        )}
      </div>
    </>
  );
}

export default function NegotiationsPage() {
  return (
    <Suspense>
      <NegotiationsTable />
    </Suspense>
  );
}
