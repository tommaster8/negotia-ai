"use client";

import { tr } from "@/lib/i18n";
import { useState } from "react";
import { ExternalLink, Loader2, RefreshCw } from "lucide-react";

import { PageHeader } from "@/components/app-shell";
import { Button, buttonVariants } from "@/components/ui/button";

export default function ReportGraphPage() {
  const [src, setSrc] = useState("/api/report/graph");
  const [loading, setLoading] = useState(true);

  function rebuild() {
    setLoading(true);
    setSrc(`/api/report/graph?rebuild=true&t=${Date.now()}`);
  }

  return (
    <div className="flex h-screen flex-col">
      <PageHeader
        title={tr("גרף הידע של הדוח")}
        description={tr("הדוח המכין ומה שהוא נשען עליו: פרקים וסעיפים, המקורות לפי סוג, מחברים, ציטוטים, איורים, טבלאות ומושגים. נבנה בקוד מקובצי ה-LaTeX, בלי מודל שפה, ומתעדכן כשהדוח משתנה.")}
        actions={
          <>
            <Button variant="outline" onClick={rebuild} disabled={loading}>
              {loading ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
              {tr("בנה מחדש")}
            </Button>
            <a href="/api/report/graph" target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline" })}>
              <ExternalLink className="size-4" />
              {tr("פתח בלשונית חדשה")}
            </a>
          </>
        }
      />
      <iframe
        key={src}
        src={src}
        title={tr("גרף הידע של הדוח")}
        onLoad={() => setLoading(false)}
        className="min-h-0 w-full flex-1 border-0"
      />
    </div>
  );
}
