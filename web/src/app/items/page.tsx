"use client";

import { useState } from "react";
import { Package, Plus, Pencil, Trash2, AlertTriangle } from "lucide-react";
import { toast } from "sonner";

import { EmptyState, PageHeader } from "@/components/app-shell";
import { ImportDialog } from "@/components/import-dialog";
import { Tone } from "@/components/status-badge";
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
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { panelSide, tr } from "@/lib/i18n";
import { ApiError, api, useApi, type ItemRow } from "@/lib/api";
import { CATEGORY_LABEL, money } from "@/lib/format";

const FIELDS = [
  "sku", "description", "category", "manufacturer", "quantity", "avg_price", "price_spread",
  "min_lead_time_days", "need_by_date", "target_price", "red_line_price", "target_lead_time_days",
] as const;
type Form = Record<(typeof FIELDS)[number], string>;
const EMPTY: Form = Object.fromEntries(FIELDS.map((f) => [f, ""])) as Form;

function strip(r: ItemRow): Form {
  return Object.fromEntries(FIELDS.map((f) => [f, String(r[f] ?? "")])) as Form;
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export default function ItemsPage() {
  const { data, loading, reload } = useApi<ItemRow[]>("/items");
  const [editing, setEditing] = useState<{ form: Form; isNew: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  async function saveAll(rows: Form[]) {
    setBusy(true);
    try {
      const r = await api<{ saved: number; warnings: string[] }>("/items", { method: "PUT", json: { rows } });
      r.warnings.forEach((w) => toast.warning(tr(w)));
      toast.success(tr("הפריטים נשמרו"));
      setEditing(null);
      reload();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      const err = e as ApiError;
      toast.error(err.message, { description: err.details.slice(0, 6).join("\n") });
    } finally {
      setBusy(false);
    }
  }

  function submit() {
    if (!editing || !data) return;
    const rows = data.map(strip);
    const idx = rows.findIndex((r) => r.sku === editing.form.sku);
    if (editing.isNew && idx >= 0) return toast.error(tr("מק״ט כבר קיים"));
    if (idx >= 0) rows[idx] = editing.form;
    else rows.push(editing.form);
    saveAll(rows);
  }

  async function remove(sku: string) {
    try {
      await api(`/items/${encodeURIComponent(sku)}`, { method: "DELETE" });
      toast(tr("הפריט נמחק"));
      reload();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setEditing((s) => s && { ...s, form: { ...s.form, [k]: e.target.value } });

  return (
    <>
      <PageHeader
        title={tr("פריטים")}
        description={tr("פריטי המדף שצריך לרכוש: כמות, מחיר שוק, תאריך גג והגבולות לסוכן")}
        actions={
          <>
            <ImportDialog
              endpoint="/items/import"
              saveEndpoint="/items"
              title={tr("ייבוא פריטים")}
              columnsHint="sku, description, category, manufacturer, quantity, avg_price, price_spread, min_lead_time_days, need_by_date"
              onSaved={reload}
            />
            <Button onClick={() => setEditing({ form: { ...EMPTY, category: "hardware" }, isNew: true })}>
              <Plus className="size-4" />
              {tr("פריט חדש")}
            </Button>
          </>
        }
      />
      <div className="p-8">
        {loading ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : !data?.length ? (
          <EmptyState
            icon={Package}
            title={tr("עוד אין פריטים")}
            description={tr("ייבאו את קובץ הפריטים (למשל הנתונים מהתעשייה האווירית) או הוסיפו פריט ידנית. מחיר המטרה והקו האדום יחושבו מהמחיר הממוצע אם לא תמלאו אותם.")}
          />
        ) : (
          <Card className="overflow-hidden p-0">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40">
                  <TableHead>{tr("מק״ט")}</TableHead>
                  <TableHead>{tr("קטגוריה")}</TableHead>
                  <TableHead className="text-end">{tr("כמות")}</TableHead>
                  <TableHead className="text-end">{tr("מחיר שוק")}</TableHead>
                  <TableHead className="text-end">{tr("מחיר מטרה")}</TableHead>
                  <TableHead className="text-end">{tr("קו אדום")}</TableHead>
                  <TableHead>{tr("תאריך גג")}</TableHead>
                  <TableHead>{tr("משא ומתן")}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((r) => {
                  const c = r.computed;
                  const tight = c && c.days_left < c.min_lead_time_days;
                  return (
                    <TableRow key={r.sku}>
                      <TableCell>
                        <div className="font-mono text-xs font-medium">{r.sku}</div>
                        <div className="max-w-56 truncate text-xs text-muted-foreground">{r.description}</div>
                      </TableCell>
                      <TableCell className="text-sm">{CATEGORY_LABEL[r.category] ?? r.category}</TableCell>
                      <TableCell className="text-end font-mono text-xs tabular-nums">{Number(r.quantity).toLocaleString()}</TableCell>
                      <TableCell className="text-end font-mono text-xs tabular-nums">{money(Number(r.avg_price))}</TableCell>
                      <TableCell className="text-end font-mono text-xs tabular-nums">
                        {money(c?.target_price)}
                        {!r.target_price && <div className="text-[10px] text-muted-foreground">{tr("מחושב")}</div>}
                      </TableCell>
                      <TableCell className="text-end font-mono text-xs tabular-nums">
                        {money(c?.red_line_price)}
                        {!r.red_line_price && <div className="text-[10px] text-muted-foreground">{tr("מחושב")}</div>}
                      </TableCell>
                      <TableCell className="text-xs">
                        <div className="font-mono">{r.need_by_date}</div>
                        {c && (
                          <div className={tight ? "text-destructive" : "text-muted-foreground"}>
                            {tight && <AlertTriangle className="me-1 inline size-3" />}
                            {tr("עוד")} {c.days_left} {tr("ימים")}
                          </div>
                        )}
                      </TableCell>
                      <TableCell>
                        {r.open_negotiations > 0 ? <Tone tone="info">{r.open_negotiations} {tr("פתוחים")}</Tone> : <span className="text-xs text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell className="text-end">
                        <div className="flex justify-end gap-1">
                          <Button variant="ghost" size="icon-sm" onClick={() => setEditing({ form: strip(r), isNew: false })}>
                            <Pencil className="size-3.5" />
                          </Button>
                          <AlertDialog>
                            <AlertDialogTrigger render={<Button variant="ghost" size="icon-sm" />}>
                              <Trash2 className="size-3.5" />
                            </AlertDialogTrigger>
                            <AlertDialogContent>
                              <AlertDialogHeader>
                                <AlertDialogTitle>{tr("למחוק את")} {r.sku}?</AlertDialogTitle>
                                <AlertDialogDescription>{tr("הפריט יוסר מהרשימה. משאים ומתנים סגורים עליו יישארו בהיסטוריה.")}</AlertDialogDescription>
                              </AlertDialogHeader>
                              <AlertDialogFooter>
                                <AlertDialogCancel>{tr("ביטול")}</AlertDialogCancel>
                                <AlertDialogAction onClick={() => remove(r.sku)}>{tr("מחיקה")}</AlertDialogAction>
                              </AlertDialogFooter>
                            </AlertDialogContent>
                          </AlertDialog>
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </Card>
        )}
      </div>

      <Sheet open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        <SheetContent side={panelSide()} className="w-full overflow-y-auto sm:max-w-md">
          <SheetHeader>
            <SheetTitle>{editing?.isNew ? tr("פריט חדש") : tr("עריכת {sku}", { sku: editing?.form.sku })}</SheetTitle>
            <SheetDescription>{tr("שדות הגבולות הם אופציונליים. אם תשאירו אותם ריקים, הם יחושבו לפי ההגדרות.")}</SheetDescription>
          </SheetHeader>
          {editing && (
            <div className="grid gap-4 px-4">
              <Field label={tr("מק״ט")}>
                <Input dir="ltr" value={editing.form.sku} onChange={set("sku")} disabled={!editing.isNew} />
              </Field>
              <Field label={tr("תיאור")}>
                <Input dir="ltr" value={editing.form.description} onChange={set("description")} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label={tr("קטגוריה")}>
                  <Select
                    items={[
                      { value: "hardware", label: tr("קשיחים") },
                      { value: "chemical", label: tr("כימיקלים") },
                    ]}
                    value={editing.form.category}
                    onValueChange={(v) => setEditing((s) => s && { ...s, form: { ...s.form, category: v as string } })}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="hardware">{tr("קשיחים")}</SelectItem>
                      <SelectItem value="chemical">{tr("כימיקלים")}</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
                <Field label={tr("יצרן")}>
                  <Input dir="ltr" value={editing.form.manufacturer} onChange={set("manufacturer")} />
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label={tr("כמות")}>
                  <Input dir="ltr" type="number" value={editing.form.quantity} onChange={set("quantity")} />
                </Field>
                <Field label={tr("מחיר שוק ממוצע (USD)")}>
                  <Input dir="ltr" type="number" step="0.0001" value={editing.form.avg_price} onChange={set("avg_price")} />
                </Field>
                <Field label={tr("זמן אספקה מינימלי (ימים)")} hint={tr("הכי מהר שספק יכול לספק")}>
                  <Input dir="ltr" type="number" value={editing.form.min_lead_time_days} onChange={set("min_lead_time_days")} />
                </Field>
                <Field label={tr("תאריך גג")} hint={tr("המועד האחרון שהפריט חייב להגיע")}>
                  <Input dir="ltr" type="date" value={editing.form.need_by_date} onChange={set("need_by_date")} />
                </Field>
              </div>
              <div className="rounded-xl border bg-muted/30 p-3">
                <div className="mb-3 text-sm font-medium">{tr("גבולות לסוכן (אופציונלי)")}</div>
                <div className="grid grid-cols-2 gap-3">
                  <Field label={tr("מחיר מטרה")}>
                    <Input dir="ltr" type="number" step="0.0001" value={editing.form.target_price} onChange={set("target_price")} placeholder={tr("מחושב")} />
                  </Field>
                  <Field label={tr("קו אדום")}>
                    <Input dir="ltr" type="number" step="0.0001" value={editing.form.red_line_price} onChange={set("red_line_price")} placeholder={tr("מחושב")} />
                  </Field>
                  <Field label={tr("זמן אספקה מטרה (ימים)")}>
                    <Input dir="ltr" type="number" value={editing.form.target_lead_time_days} onChange={set("target_lead_time_days")} placeholder={tr("מחושב")} />
                  </Field>
                  <Field label={tr("סטיית מחיר (±)")}>
                    <Input dir="ltr" type="number" step="0.0001" value={editing.form.price_spread} onChange={set("price_spread")} />
                  </Field>
                </div>
              </div>
            </div>
          )}
          <SheetFooter>
            <Button onClick={submit} disabled={busy}>
              {tr("שמירה")}
            </Button>
          </SheetFooter>
        </SheetContent>
      </Sheet>
    </>
  );
}
