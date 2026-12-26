"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Plus, Send } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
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
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { tr } from "@/lib/i18n";
import { api, useApi, type ItemRow } from "@/lib/api";
import { money } from "@/lib/format";

type Eligible = { supplier_id: string; name: string; email: string; country: string; reasons: string[] };
type StartResult = { supplier_id: string; ok: boolean; tag?: string; id?: number; error?: string };

export function NewNegotiationDialog({ defaultSku, onStarted }: { defaultSku?: string; onStarted?: () => void }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [sku, setSku] = useState<string | null>(defaultSku ?? null);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const { data: items } = useApi<ItemRow[]>(open ? "/items" : null);
  const [eligible, setEligible] = useState<Eligible[] | null>(null);

  useEffect(() => {
    if (!sku || !open) return;
    api<Eligible[]>(`/suppliers/eligible/${encodeURIComponent(sku)}`).then(setEligible).catch((e) => toast.error(e.message));
  }, [sku, open]);

  function chooseItem(v: string) {
    setSku(v);
    setEligible(null);
    setPicked([]);
  }

  const item = items?.find((i) => i.sku === sku)?.computed;

  async function start() {
    if (!sku) return;
    setBusy(true);
    try {
      const res = await api<StartResult[]>("/negotiations", { method: "POST", json: { sku, supplier_ids: picked } });
      const ok = res.filter((r) => r.ok);
      res.filter((r) => !r.ok).forEach((r) => toast.error(`${r.supplier_id}: ${r.error}`));
      if (ok.length) {
        toast.success(tr("נפתחו {length} משאים ומתנים. בקשות הצעת המחיר ממתינות לאישור שלכם.", { length: ok.length }));
        setOpen(false);
        onStarted?.();
        window.dispatchEvent(new Event("negotia:refresh"));
        router.push(ok.length === 1 ? `/negotiations/${ok[0].id}` : "/approvals");
      }
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button />}>
        <Plus className="size-4" />
        {tr("משא ומתן חדש")}
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{tr("משא ומתן חדש")}</DialogTitle>
          <DialogDescription>
            {tr("בוחרים פריט וספקים. הסוכן מכין בקשת הצעת מחיר לכל ספק, ומייל ראשון לספק תמיד ממתין לאישור שלכם.")}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-5">
          <div className="space-y-2">
            <Label>{tr("פריט")}</Label>
            <Select
              items={(items ?? []).map((i) => ({ value: i.sku, label: `${i.sku} · ${i.description}` }))}
              value={sku}
              onValueChange={(v) => chooseItem(v as string)}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder={items?.length === 0 ? tr("אין פריטים. הוסיפו בעמוד פריטים") : tr("בחרו פריט")} />
              </SelectTrigger>
              <SelectContent>
                {(items ?? []).map((i) => (
                  <SelectItem key={i.sku} value={i.sku}>
                    <span className="font-mono">{i.sku}</span> · {i.description}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {item && (
              <div className="grid grid-cols-3 gap-2 rounded-lg bg-muted/60 p-3 text-xs">
                <div>
                  <div className="text-muted-foreground">{tr("כמות")}</div>
                  <div className="font-mono">{item.quantity.toLocaleString()}</div>
                </div>
                <div>
                  <div className="text-muted-foreground">{tr("מחיר מטרה")}</div>
                  <div className="font-mono">{money(item.target_price)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground">{tr("נשארו עד תאריך הגג")}</div>
                  <div className="font-mono">{item.days_left} {tr("ימים")}</div>
                </div>
              </div>
            )}
          </div>

          {sku && (
            <div className="space-y-2">
              <Label>{tr("ספקים")}</Label>
              <div className="max-h-64 space-y-1 overflow-y-auto rounded-lg border p-1">
                {eligible === null && <div className="p-3 text-sm text-muted-foreground">{tr("טוען...")}</div>}
                {eligible?.length === 0 && (
                  <div className="p-3 text-sm text-muted-foreground">{tr("אין ספקים במערכת. הוסיפו בעמוד ספקים.")}</div>
                )}
                {eligible?.map((s) => {
                  const blocked = s.reasons.length > 0;
                  const checked = picked.includes(s.supplier_id);
                  return (
                    <label
                      key={s.supplier_id}
                      className={`flex items-start gap-3 rounded-md p-2.5 ${blocked ? "opacity-55" : "cursor-pointer hover:bg-accent/50"}`}
                    >
                      <Checkbox
                        className="mt-0.5"
                        checked={checked}
                        disabled={blocked}
                        onCheckedChange={(v) =>
                          setPicked((p) => (v ? [...p, s.supplier_id] : p.filter((x) => x !== s.supplier_id)))
                        }
                      />
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium">
                          {s.name} <span className="font-normal text-muted-foreground">· {s.country}</span>
                        </div>
                        <div className="truncate font-mono text-xs text-muted-foreground" dir="ltr">
                          {s.email}
                        </div>
                        {blocked && <div className="text-xs text-destructive">{s.reasons.join(" · ")}</div>}
                      </div>
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button onClick={start} disabled={!sku || picked.length === 0 || busy}>
            <Send className="size-4" />
            {tr("הכן בקשות הצעת מחיר (")}{picked.length})
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
