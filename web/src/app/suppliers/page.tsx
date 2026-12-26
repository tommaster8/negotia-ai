"use client";

import { useState } from "react";
import { Building2, Plus, Pencil, Trash2, Search, ShieldCheck, ShieldAlert, ExternalLink, Loader2 } from "lucide-react";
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
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { panelSide, tr } from "@/lib/i18n";
import { ApiError, api, useApi, type ItemRow, type SupplierRow } from "@/lib/api";
import { CATEGORY_LABEL, KIND_LABEL, relTime } from "@/lib/format";

type Row = Omit<SupplierRow, "negotiations" | "deals" | "last_contact" | "blocked_reasons">;
const EMPTY: Row = {
  supplier_id: "", name: "", email: "", country: "", kind: "distributor", categories: "hardware",
  manufacturers: "*", quality: 3.5, as9100: true, persona: "balanced",
};

function strip(s: SupplierRow): Row {
  const { negotiations: _n, deals: _d, last_contact: _l, blocked_reasons: _b, ...rest } = s;
  return rest;
}

type Candidate = Row & { add: boolean; status: string; confidence: string; source_url: string; evidence: string };

function DiscoverDialog({ existing, onAdd }: { existing: Row[]; onAdd: (rows: Row[]) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [sku, setSku] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [cands, setCands] = useState<Candidate[] | null>(null);
  const { data: items } = useApi<ItemRow[]>(open ? "/items" : null);

  async function search() {
    setBusy(true);
    setCands(null);
    try {
      setCands(await api<Candidate[]>("/suppliers/discover", { method: "POST", json: { sku } }));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function add() {
    const chosen = (cands ?? []).filter((c) => c.add && c.status === "אפשר להוסיף");
    await onAdd([
      ...existing,
      ...chosen.map(({ add: _a, status: _s, confidence: _c, source_url: _u, evidence: _e, ...r }) => ({ ...r, supplier_id: "" })),
    ]);
    setOpen(false);
    setCands(null);
  }

  const chosenCount = (cands ?? []).filter((c) => c.add && c.status === "אפשר להוסיף").length;

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" />}>
        <Search className="size-4" />
        {tr("מצא ספקים באינטרנט")}
      </DialogTrigger>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{tr("חיפוש ספקים למק״ט")}</DialogTitle>
          <DialogDescription>
            {tr("Claude מחפש מפיצים ויצרנים שמוכרים את הפריט, ואת כתובת המייל וההסמכה שלהם. רק כתובות שמופיעות באתר נלקחות, בלי ניחושים. חיפוש לוקח 1-3 דקות ועולה כמה סנטים עד דולר.")}
          </DialogDescription>
        </DialogHeader>
        <div className="flex gap-2">
          <Select
            items={(items ?? []).map((i) => ({ value: i.sku, label: `${i.sku} · ${i.description}` }))}
            value={sku}
            onValueChange={(v) => setSku(v as string)}
          >
            <SelectTrigger className="flex-1">
              <SelectValue placeholder={tr("בחרו פריט")} />
            </SelectTrigger>
            <SelectContent>
              {(items ?? []).map((i) => (
                <SelectItem key={i.sku} value={i.sku}>
                  {i.sku} · {i.description}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button onClick={search} disabled={!sku || busy}>
            {busy ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
            {busy ? tr("מחפש...") : tr("חפש")}
          </Button>
        </div>

        {cands && (
          <div className="max-h-[50vh] space-y-2 overflow-y-auto">
            {cands.length === 0 && <p className="text-sm text-muted-foreground">{tr("לא נמצאו ספקים.")}</p>}
            {cands.map((c, i) => {
              const can = c.status === "אפשר להוסיף";
              return (
                <label key={i} className={`flex gap-3 rounded-lg border p-3 ${can ? "cursor-pointer hover:bg-accent/40" : "opacity-60"}`}>
                  <Checkbox
                    className="mt-1"
                    checked={c.add && can}
                    disabled={!can}
                    onCheckedChange={(v) => setCands((cs) => cs!.map((x, j) => (j === i ? { ...x, add: !!v } : x)))}
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{c.name}</span>
                      <span className="text-xs text-muted-foreground">
                        {c.country} · {KIND_LABEL[c.kind]}
                      </span>
                      {c.as9100 ? (
                        <Tone tone="success">
                          <ShieldCheck className="size-3" />
                          AS9100/9120
                        </Tone>
                      ) : (
                        <Tone tone="muted">{tr("הסמכה לא נמצאה")}</Tone>
                      )}
                      <Tone tone={c.confidence === "high" ? "success" : c.confidence === "medium" ? "info" : "warning"}>
                        {tr("ביטחון")} {c.confidence === "high" ? tr("גבוה") : c.confidence === "medium" ? tr("בינוני") : tr("נמוך")}
                      </Tone>
                      {!can && <Tone tone="warning">{tr(c.status)}</Tone>}
                    </div>
                    {c.email && (
                      <div className="font-mono text-xs" dir="ltr">
                        {c.email}
                      </div>
                    )}
                    <p className="text-xs text-muted-foreground" dir="ltr">
                      {c.evidence}
                    </p>
                    {c.source_url?.startsWith("http") && (
                      <a href={c.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary-ink hover:underline" dir="ltr">
                        {c.source_url.replace(/^https?:\/\//, "").slice(0, 70)}
                        <ExternalLink className="size-3" />
                      </a>
                    )}
                  </div>
                </label>
              );
            })}
          </div>
        )}
        <DialogFooter>
          <Button onClick={add} disabled={chosenCount === 0}>
            {tr("הוסף")} {chosenCount} {tr("ספקים@lower")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function SuppliersPage() {
  const { data, loading, reload } = useApi<SupplierRow[]>("/suppliers");
  const { data: settings } = useApi<{ countries: string[] }>("/settings");
  const [editing, setEditing] = useState<{ row: Row; isNew: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  async function saveAll(rows: Row[]) {
    setBusy(true);
    try {
      const r = await api<{ saved: number; warnings: string[] }>("/suppliers", { method: "PUT", json: { rows } });
      r.warnings.slice(0, 4).forEach((w) => toast.warning(tr(w)));
      toast.success(tr("הספקים נשמרו"));
      setEditing(null);
      reload();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      const err = e as ApiError;
      toast.error(err.message, { description: err.details.slice(0, 6).join("\n") });
      throw e;
    } finally {
      setBusy(false);
    }
  }

  function submit() {
    if (!editing || !data) return;
    const rows = data.map(strip);
    const idx = rows.findIndex((r) => r.supplier_id && r.supplier_id === editing.row.supplier_id);
    if (idx >= 0) rows[idx] = editing.row;
    else rows.push(editing.row);
    saveAll(rows).catch(() => {});
  }

  const set = <K extends keyof Row>(k: K, v: Row[K]) => setEditing((s) => s && { ...s, row: { ...s.row, [k]: v } });
  const existing = (data ?? []).map(strip);
  const countries = settings?.countries ?? [];

  return (
    <>
      <PageHeader
        title={tr("ספקים")}
        description={tr("הספקים האמיתיים שהסוכן פונה אליהם במייל")}
        actions={
          <>
            <DiscoverDialog existing={existing} onAdd={(rows) => saveAll(rows)} />
            <ImportDialog
              endpoint="/suppliers/import"
              saveEndpoint="/suppliers"
              title={tr("ייבוא ספקים")}
              columnsHint="name, email, country, kind, categories, manufacturers, quality, as9100"
              onSaved={reload}
            />
            <Button onClick={() => setEditing({ row: { ...EMPTY }, isNew: true })}>
              <Plus className="size-4" />
              {tr("ספק חדש")}
            </Button>
          </>
        }
      />
      <div className="p-8">
        {loading ? (
          <Skeleton className="h-64 rounded-xl" />
        ) : !data?.length ? (
          <EmptyState
            icon={Building2}
            title={tr("עוד אין ספקים")}
            description={tr("הוסיפו ספק ידנית, ייבאו רשימה, או חפשו ספקים באינטרנט לפי מק״ט.")}
          />
        ) : (
          <Card className="overflow-hidden p-0">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/40">
                  <TableHead>{tr("ספק")}</TableHead>
                  <TableHead>{tr("מדינה")}</TableHead>
                  <TableHead>{tr("סוג")}</TableHead>
                  <TableHead>{tr("קטגוריות")}</TableHead>
                  <TableHead>{tr("הסמכה")}</TableHead>
                  <TableHead className="text-center">{tr("איכות")}</TableHead>
                  <TableHead className="text-center">{tr("משאים ומתנים")}</TableHead>
                  <TableHead>{tr("פנייה אחרונה")}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((s) => (
                  <TableRow key={s.supplier_id}>
                    <TableCell>
                      <div className="font-medium">{s.name}</div>
                      <div className="font-mono text-xs text-muted-foreground" dir="ltr">
                        {s.email}
                      </div>
                      {s.blocked_reasons.length > 0 && (
                        <div className="mt-1 text-xs text-destructive">{tr("לא ייפנו אליו:")} {s.blocked_reasons.map((r) => tr(r)).join(" · ")}</div>
                      )}
                    </TableCell>
                    <TableCell className="text-sm">{s.country}</TableCell>
                    <TableCell className="text-sm">{KIND_LABEL[s.kind] ?? s.kind}</TableCell>
                    <TableCell className="text-xs">
                      {s.categories
                        .split(";")
                        .map((c) => CATEGORY_LABEL[c] ?? c)
                        .join(", ")}
                    </TableCell>
                    <TableCell>
                      {s.as9100 ? (
                        <Tone tone="success">
                          <ShieldCheck className="size-3" />
                          AS9100
                        </Tone>
                      ) : (
                        <Tone tone="warning">
                          <ShieldAlert className="size-3" />
                          {tr("לא מאומת")}
                        </Tone>
                      )}
                    </TableCell>
                    <TableCell className="text-center font-mono text-xs tabular-nums">{Number(s.quality).toFixed(1)}</TableCell>
                    <TableCell className="text-center text-xs tabular-nums">
                      {s.negotiations}
                      {s.deals > 0 && <span className="text-success"> ({s.deals} {tr(s.deals === 1 ? "עסקאות)@one" : "עסקאות)")}</span>}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">{s.last_contact ? relTime(s.last_contact) : "—"}</TableCell>
                    <TableCell className="text-end">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="icon-sm" onClick={() => setEditing({ row: strip(s), isNew: false })}>
                          <Pencil className="size-3.5" />
                        </Button>
                        <AlertDialog>
                          <AlertDialogTrigger render={<Button variant="ghost" size="icon-sm" />}>
                            <Trash2 className="size-3.5" />
                          </AlertDialogTrigger>
                          <AlertDialogContent>
                            <AlertDialogHeader>
                              <AlertDialogTitle>{tr("להסיר את")} {s.name}?</AlertDialogTitle>
                              <AlertDialogDescription>{tr("הספק יוסר מהרשימה. היסטוריית המשאים והמתנים מולו נשמרת.")}</AlertDialogDescription>
                            </AlertDialogHeader>
                            <AlertDialogFooter>
                              <AlertDialogCancel>{tr("ביטול")}</AlertDialogCancel>
                              <AlertDialogAction
                                onClick={() => saveAll(existing.filter((r) => r.supplier_id !== s.supplier_id)).catch(() => {})}
                              >
                                {tr("הסרה")}
                              </AlertDialogAction>
                            </AlertDialogFooter>
                          </AlertDialogContent>
                        </AlertDialog>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
        )}
      </div>

      <Sheet open={!!editing} onOpenChange={(o) => !o && setEditing(null)}>
        <SheetContent side={panelSide()} className="w-full overflow-y-auto sm:max-w-md">
          <SheetHeader>
            <SheetTitle>{editing?.isNew ? tr("ספק חדש") : tr("עריכת {name}", { name: editing?.row.name })}</SheetTitle>
            <SheetDescription>{tr("הסוכן פונה רק לספקים שעומדים בחוקים שבהגדרות (מדינות, הסמכה, איכות).")}</SheetDescription>
          </SheetHeader>
          {editing && (
            <div className="grid gap-4 px-4">
              <div className="space-y-1.5">
                <Label>{tr("שם")}</Label>
                <Input value={editing.row.name} onChange={(e) => set("name", e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label>{tr("מייל למכירות / RFQ")}</Label>
                <Input dir="ltr" type="email" value={editing.row.email} onChange={(e) => set("email", e.target.value)} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>{tr("מדינה")}</Label>
                  <Select items={countries.map((c) => ({ value: c, label: c }))} value={editing.row.country || null} onValueChange={(v) => set("country", v as string)}>
                    <SelectTrigger className="w-full">
                      <SelectValue placeholder={tr("בחרו")} />
                    </SelectTrigger>
                    <SelectContent>
                      {countries.map((c) => (
                        <SelectItem key={c} value={c}>
                          {c}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label>{tr("סוג")}</Label>
                  <Select
                    items={[
                      { value: "distributor", label: tr("מפיץ") },
                      { value: "manufacturer", label: tr("יצרן") },
                    ]}
                    value={editing.row.kind}
                    onValueChange={(v) => set("kind", v as string)}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="distributor">{tr("מפיץ")}</SelectItem>
                      <SelectItem value="manufacturer">{tr("יצרן")}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
              <div className="space-y-2">
                <Label>{tr("קטגוריות")}</Label>
                <div className="flex gap-4">
                  {(["hardware", "chemical"] as const).map((c) => {
                    const cats = editing.row.categories.split(";").filter(Boolean);
                    return (
                      <label key={c} className="flex items-center gap-2 text-sm">
                        <Checkbox
                          checked={cats.includes(c)}
                          onCheckedChange={(v) =>
                            set("categories", (v ? [...cats, c] : cats.filter((x) => x !== c)).join(";"))
                          }
                        />
                        {CATEGORY_LABEL[c]}
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="space-y-1.5">
                <Label>{tr("יצרנים שהוא מוכר")}</Label>
                <Input dir="ltr" value={editing.row.manufacturers} onChange={(e) => set("manufacturers", e.target.value)} />
                <p className="text-xs text-muted-foreground">{tr("* = כל היצרנים, או רשימה מופרדת ב-;")}</p>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>{tr("דירוג איכות (1-5)")}</Label>
                  <Input dir="ltr" type="number" step="0.1" min={1} max={5} value={editing.row.quality} onChange={(e) => set("quality", Number(e.target.value))} />
                </div>
                <label className="flex items-center justify-between gap-2 self-end rounded-lg border px-3 py-2 text-sm">
                  {tr("AS9100 מאומת")}
                  <Switch checked={editing.row.as9100} onCheckedChange={(v) => set("as9100", v)} />
                </label>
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
