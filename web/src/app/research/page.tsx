"use client";

import { useState } from "react";
import { FlaskConical, Play, Loader2, Info } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { localized, tr } from "@/lib/i18n";
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Conversations, type Scenario } from "./conversations";

const BUYERS = localized([
  { id: "hybrid", label: "היברידי", text: "פונקציית החלטה (Faratin) + LLM שמנסח" },
  { id: "hybrid_comp", label: "היברידי + תחרות", text: "כמו היברידי, ומציין לכל ספק הצעה טובה יותר שקיבל מספק אחר" },
  { id: "hybrid_learn", label: "היברידי + למידת ספק", text: "כמו היברידי + תחרות, ולומד מעסקאות קודמות איך כל ספק מוותר ומתי הוא נסגר" },
  { id: "hybrid_model", label: "היברידי + הערכת ספק בזמן אמת", text: "מעריך תוך כדי השיחה את המחיר המינימלי של הספק ומתי ייסגר, ומציע מעליו בדיוק בזמן" },
  { id: "hybrid_pkg", label: "היברידי + הצעות חבילה", text: "מצרף להצעה חבילות חלופיות (תשלום מוקדם תמורת הנחה, אם אושר), והספק בוחר" },
  { id: "hybrid_plus", label: "הערכה בזמן אמת + חבילות", text: "שני השיפורים יחד" },
  { id: "accept_first", label: "מצב קיים", text: "מקבל את ההצעה הראשונה בתוך הגבולות" },
  { id: "llm", label: "LLM בלבד", text: "המודל מחליט לבד. קורא ל-API בכל סבב, עולה כסף" },
]);
const PERSONAS = localized([
  { id: "tough", label: "קשוח" },
  { id: "balanced", label: "מאוזן" },
  { id: "flexible", label: "גמיש" },
  { id: "slow", label: "איטי" },
]);
const BUYER_LABEL: Record<string, string> = localized(Object.fromEntries(BUYERS.map((b) => [b.id, b.label])));
const PERSONA_LABEL: Record<string, string> = localized(Object.fromEntries(PERSONAS.map((p) => [p.id, p.label])));

type Summary = {
  buyer: string;
  persona?: string;
  items: number;
  deal_rate: number;
  met_price_rate: number;
  met_lead_time_rate: number;
  met_both_rate: number;
  avg_savings_vs_avg_pct: number | null;
  avg_rounds: number;
  guard_interventions: number;
};
type AutonomySummary = Summary & {
  autonomy: number;
  approvals_per_item: number;
  avg_delay_days: number;
  late: number;
  unreviewed_binding: number;
};
type Result = {
  by_buyer: Summary[];
  by_buyer_persona: Summary[];
  autonomy: AutonomySummary[];
  runs: number;
  scenarios: Scenario[];
};

const LEVELS: Record<number, { label: string; text: string }> = localized({
  1: { label: "1 · ידני", text: "כל הודעה ממתינה לאישור הקניין" },
  2: { label: "2 · עד מחיר המטרה", text: "הצעות נגד עד מחיר המטרה יוצאות לבד (המדיניות במייל האמיתי)" },
  3: { label: "3 · עד הקו האדום", text: "הכל יוצא לבד, כולל סגירת עסקה. רק ניתוק מגעים ממתין" },
});

function Bar({ value }: { value: number }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
      <span className="w-10 font-mono text-xs tabular-nums">{pct(value)}</span>
    </div>
  );
}

function ResultTable({ rows, withPersona }: { rows: Summary[]; withPersona?: boolean }) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="bg-muted/40">
          <TableHead>{tr("סוכן קונה")}</TableHead>
          {withPersona && <TableHead>{tr("פרופיל ספק")}</TableHead>}
          <TableHead className="text-center">{tr("תרחישים")}</TableHead>
          <TableHead>{tr("נסגרה עסקה")}</TableHead>
          <TableHead>{tr("עמד במחיר")}</TableHead>
          <TableHead>{tr("עמד בזמן")}</TableHead>
          <TableHead>{tr("עמד בשניהם")}</TableHead>
          <TableHead className="text-end">{tr("חיסכון מול ממוצע")}</TableHead>
          <TableHead className="text-center">{tr("חסימות קו אדום")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r, i) => (
          <TableRow key={i}>
            <TableCell className="font-medium">{BUYER_LABEL[r.buyer] ?? r.buyer}</TableCell>
            {withPersona && <TableCell>{PERSONA_LABEL[r.persona ?? ""] ?? r.persona}</TableCell>}
            <TableCell className="text-center tabular-nums">{r.items}</TableCell>
            <TableCell>
              <Bar value={r.deal_rate} />
            </TableCell>
            <TableCell>
              <Bar value={r.met_price_rate} />
            </TableCell>
            <TableCell>
              <Bar value={r.met_lead_time_rate} />
            </TableCell>
            <TableCell>
              <Bar value={r.met_both_rate} />
            </TableCell>
            <TableCell className="text-end font-mono text-xs tabular-nums">
              {r.avg_savings_vs_avg_pct === null ? "—" : `${r.avg_savings_vs_avg_pct.toFixed(1)}%`}
            </TableCell>
            <TableCell className="text-center tabular-nums">{r.guard_interventions}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function AutonomyTable({ rows }: { rows: AutonomySummary[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="bg-muted/40">
          <TableHead>{tr("סוכן קונה")}</TableHead>
          <TableHead>{tr("רמת אוטונומיה")}</TableHead>
          <TableHead className="text-center">{tr("אישורים לפריט")}</TableHead>
          <TableHead className="text-center">{tr("השהיה ממוצעת")}</TableHead>
          <TableHead className="text-center">{tr("הגיעו באיחור")}</TableHead>
          <TableHead>{tr("עמד בזמן")}</TableHead>
          <TableHead>{tr("עמד בשניהם")}</TableHead>
          <TableHead className="text-center">{tr("החלטות מחייבות בלי בדיקה")}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r, i) => (
          <TableRow key={i}>
            <TableCell className="font-medium">{BUYER_LABEL[r.buyer] ?? r.buyer}</TableCell>
            <TableCell>
              <span className="font-medium">{LEVELS[r.autonomy]?.label ?? r.autonomy}</span>
              <span className="block w-64 text-xs whitespace-normal text-muted-foreground">{LEVELS[r.autonomy]?.text}</span>
            </TableCell>
            <TableCell className="text-center font-mono text-xs tabular-nums">{r.approvals_per_item.toFixed(1)}</TableCell>
            <TableCell className="text-center font-mono text-xs tabular-nums">{r.avg_delay_days.toFixed(1)} {tr("ימים")}</TableCell>
            <TableCell className="text-center tabular-nums">{r.late}</TableCell>
            <TableCell>
              <Bar value={r.met_lead_time_rate} />
            </TableCell>
            <TableCell>
              <Bar value={r.met_both_rate} />
            </TableCell>
            <TableCell className={cn("text-center tabular-nums", r.unreviewed_binding > 0 && "font-semibold text-destructive")}>
              {r.unreviewed_binding}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export default function ResearchPage() {
  const [buyers, setBuyers] = useState(["hybrid", "hybrid_comp", "accept_first"]);
  const [personas, setPersonas] = useState(PERSONAS.map((p) => p.id));
  const [seeds, setSeeds] = useState(3);
  const [delay, setDelay] = useState(1);
  const [payment, setPayment] = useState(false);
  const [ranDelay, setRanDelay] = useState(1);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);

  const toggle = (list: string[], set: (v: string[]) => void, id: string, on: boolean) =>
    set(on ? [...list, id] : list.filter((x) => x !== id));

  async function run() {
    setBusy(true);
    try {
      setRanDelay(delay);
      setResult(await api<Result>("/research/run", { method: "POST", json: { buyers, personas, seeds, approval_delay: delay, issues: payment ? ["payment"] : [] } }));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={tr("מחקר")} description={tr("ניסוי השוואתי בין סוכני קנייה, לעבודה הסמינריונית")} />
      <div className="space-y-6 p-8">
        <Alert>
          <Info className="size-4" />
          <AlertTitle>{tr("סימולציה על נתונים מומצאים")}</AlertTitle>
          <AlertDescription>
            {tr("האזור הזה נפרד מהמערכת האמיתית. הוא רץ על 20 פריטים ו-12 ספקים מומצאים (data/research), מול ספקים מדומים עם פרופילי התנהגות, ולא שולח שום מייל.")}
          </AlertDescription>
        </Alert>

        <Card>
          <CardHeader>
            <CardTitle>{tr("הגדרת ניסוי")}</CardTitle>
            <CardDescription>{tr("כל פריט רץ מול כל פרופיל ספק, בכמה חזרות")}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-6 md:grid-cols-3">
            <div className="space-y-2">
              <Label>{tr("סוכני קנייה להשוואה")}</Label>
              {BUYERS.map((b) => (
                <label key={b.id} className="flex items-start gap-2 text-sm">
                  <Checkbox className="mt-0.5" checked={buyers.includes(b.id)} onCheckedChange={(v) => toggle(buyers, setBuyers, b.id, !!v)} />
                  <span>
                    <span className="font-medium">{b.label}</span>
                    <span className="block text-xs text-muted-foreground">{b.text}</span>
                  </span>
                </label>
              ))}
            </div>
            <div className="space-y-2">
              <Label>{tr("פרופילי ספקים")}</Label>
              {PERSONAS.map((p) => (
                <label key={p.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={personas.includes(p.id)} onCheckedChange={(v) => toggle(personas, setPersonas, p.id, !!v)} />
                  {p.label}
                </label>
              ))}
            </div>
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label>{tr("חזרות")}</Label>
                <Input dir="ltr" type="number" min={1} max={20} value={seeds} onChange={(e) => setSeeds(Number(e.target.value))} />
              </div>
              <label className="flex items-start gap-2 text-sm">
                <Checkbox className="mt-0.5" checked={payment} onCheckedChange={(v) => setPayment(!!v)} />
                <span>
                  <span className="font-medium">{tr("לאשר משא ומתן על תנאי תשלום")}</span>
                  <span className="block text-xs text-muted-foreground">
                    {tr("תשלום תוך 30 יום במקום 60, תמורת הנחה. כל הצעה כזו ממתינה לאישור הקניין")}
                  </span>
                </span>
              </label>
              <div className="space-y-1.5">
                <Label>{tr("ימי השהיה לכל אישור")}</Label>
                <Input dir="ltr" type="number" min={0} max={5} step={0.5} value={delay} onChange={(e) => setDelay(Number(e.target.value))} />
              </div>
              <Button onClick={run} disabled={busy || !buyers.length || !personas.length} className="w-full">
                {busy ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
                {busy ? tr("מריץ...") : tr("הרץ ניסוי")}
              </Button>
              {buyers.includes("llm") && (
                <p className="text-xs text-[oklch(0.45_0.12_60)]">{tr("סוכן ה-LLM מבצע קריאה ל-API בכל סבב. התחילו עם חזרה אחת.")}</p>
              )}
            </div>
          </CardContent>
        </Card>

        {result ? (
          <>
            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle>{tr("לפי סוכן קונה")}</CardTitle>
                <CardDescription>{result.runs} {tr("תרחישים. מדד ההצלחה של התעשייה: עמידה במחיר המטרה ובזמן המטרה יחד.")}</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <ResultTable rows={result.by_buyer} />
              </CardContent>
            </Card>
            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle>{tr("לפי סוכן ופרופיל ספק")}</CardTitle>
                <CardDescription>{tr("השערה 3: הפער אמור לגדול מול ספקים קשוחים")}</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <ResultTable rows={result.by_buyer_persona} withPersona />
              </CardContent>
            </Card>
            {result.autonomy.length > 0 && (
              <Card className="overflow-hidden">
                <CardHeader>
                  <CardTitle>{tr("ניסוי אוטונומיה")}</CardTitle>
                  <CardDescription>
                    {tr("אותם משאים ומתנים, בשלוש מדיניות אישורים. כל אישור מוסיף")} {ranDelay} {tr(ranDelay === 1 ? "ימים, והזמנה שמגיעה אחרי המועד הנדרש נספרת ככישלון. החלטה מחייבת היא סגירת עסקה או ניתוק מגעים.@one" : "ימים, והזמנה שמגיעה אחרי המועד הנדרש נספרת ככישלון. החלטה מחייבת היא סגירת עסקה או ניתוק מגעים.")}
                  </CardDescription>
                </CardHeader>
                <CardContent className="p-0">
                  <AutonomyTable rows={result.autonomy} />
                </CardContent>
              </Card>
            )}
            <Conversations scenarios={result.scenarios} buyerLabel={BUYER_LABEL} personaLabel={PERSONA_LABEL} />
          </>
        ) : (
          <div className="flex items-center gap-3 rounded-xl border border-dashed p-8 text-sm text-muted-foreground">
            <FlaskConical className="size-5" />
            {tr("הריצו ניסוי כדי לראות תוצאות.")}
          </div>
        )}
      </div>
    </>
  );
}
