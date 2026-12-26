"use client";

import { useState } from "react";
import { FileUp, AlertTriangle, XCircle } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { tr } from "@/lib/i18n";
import { ApiError, api, upload } from "@/lib/api";

type Preview = {
  rows: Record<string, unknown>[];
  added: number;
  updated: number;
  errors: string[];
  warnings: string[];
  unknown_columns?: string[];
};

/** Upload CSV/Excel -> server merges into the current list -> preview -> save the merged list. */
export function ImportDialog({
  endpoint,
  saveEndpoint,
  title,
  columnsHint,
  onSaved,
}: {
  endpoint: string;
  saveEndpoint: string;
  title: string;
  columnsHint: string;
  onSaved: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);

  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    try {
      setPreview(await upload<Preview>(endpoint, file));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!preview) return;
    setBusy(true);
    try {
      await api(saveEndpoint, { method: "PUT", json: { rows: preview.rows } });
      toast.success(tr("נשמר: {added} חדשים, {updated} עודכנו", { added: preview.added, updated: preview.updated }));
      setOpen(false);
      setPreview(null);
      onSaved();
    } catch (e) {
      const err = e as ApiError;
      toast.error(err.message, { description: err.details.slice(0, 5).join("\n") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) setPreview(null);
      }}
    >
      <DialogTrigger render={<Button variant="outline" />}>
        <FileUp className="size-4" />
        {tr("ייבוא מקובץ")}
      </DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {tr("קובץ CSV או Excel. שורה עם מזהה שכבר קיים מעדכנת רק את העמודות שמולאו, ושורה חדשה נוספת לרשימה.")}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed p-6 text-center transition-colors hover:border-primary/50 hover:bg-accent/30">
            <FileUp className="size-6 text-muted-foreground" />
            <span className="text-sm font-medium">{busy ? tr("קורא את הקובץ...") : tr("בחרו קובץ")}</span>
            <span className="text-xs text-muted-foreground" dir="ltr">
              {columnsHint}
            </span>
            <input type="file" accept=".csv,.xlsx,.xls" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
          </label>

          {preview && (
            <div className="space-y-2 text-sm">
              <div className="flex gap-4">
                <span>
                  <b className="tabular-nums">{preview.added}</b> {tr("חדשים")}
                </span>
                <span>
                  <b className="tabular-nums">{preview.updated}</b> {tr("יעודכנו")}
                </span>
                <span className="text-muted-foreground">
                  {tr("סה״כ ברשימה אחרי השמירה:")} <b className="tabular-nums">{preview.rows.length}</b>
                </span>
              </div>
              {!!preview.unknown_columns?.length && (
                <div className="rounded-lg bg-muted p-2 text-xs">
                  {tr("עמודות שלא זוהו ולא ייובאו:")} <span dir="ltr">{preview.unknown_columns.join(", ")}</span>
                </div>
              )}
              {preview.errors.map((e) => (
                <div key={e} className="flex items-start gap-2 text-xs text-destructive">
                  <XCircle className="mt-0.5 size-3.5 shrink-0" />
                  {e}
                </div>
              ))}
              {preview.warnings.map((w) => (
                <div key={w} className="flex items-start gap-2 text-xs text-[oklch(0.45_0.12_60)]">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
                  {w}
                </div>
              ))}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button onClick={save} disabled={!preview || preview.errors.length > 0 || busy}>
            {tr("שמירה")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
