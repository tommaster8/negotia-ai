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
import { api } from "@/lib/api";
import { pct } from "@/lib/format";
import { Conversations, type Scenario } from "./conversations";

const BUYERS = [
  { id: "hybrid", label: "היברידי", text: "פונקציית החלטה (Faratin) + LLM שמנסח" },
  { id: "hybrid_comp", label: "היברידי + תחרות", text: "כמו היברידי, ומציין לכל ספק הצעה טובה יותר שקיבל מספק אחר" },
  { id: "hybrid_learn", label: "היברידי + למידת ספק", text: "כמו היברידי + תחרות, ולומד מעסקאות קודמות איך כל ספק מוותר ומתי הוא נסגר" },
  { id: "accept_first", label: "מצב קיים", text: "מקבל את ההצעה הראשונה בתוך הגבולות" },
  { id: "llm", label: "LLM בלבד", text: "המודל מחליט לבד. קורא ל-API בכל סבב, עולה כסף" },
];
const PERSONAS = [
  { id: "tough", label: "קשוח" },
  { id: "balanced", label: "מאוזן" },
  { id: "flexible", label: "גמיש" },
  { id: "slow", label: "איטי" },
];
const BUYER_LABEL: Record<string, string> = Object.fromEntries(BUYERS.map((b) => [b.id, b.label]));
const PERSONA_LABEL: Record<string, string> = Object.fromEntries(PERSONAS.map((p) => [p.id, p.label]));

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
type Result = { by_buyer: Summary[]; by_buyer_persona: Summary[]; runs: number; scenarios: Scenario[] };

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
          <TableHead>סוכן קונה</TableHead>
          {withPersona && <TableHead>פרופיל ספק</TableHead>}
          <TableHead className="text-center">תרחישים</TableHead>
          <TableHead>נסגרה עסקה</TableHead>
          <TableHead>עמד במחיר</TableHead>
          <TableHead>עמד בזמן</TableHead>
          <TableHead>עמד בשניהם</TableHead>
          <TableHead className="text-end">חיסכון מול ממוצע</TableHead>
          <TableHead className="text-center">חסימות קו אדום</TableHead>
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

export default function ResearchPage() {
  const [buyers, setBuyers] = useState(["hybrid", "hybrid_comp", "accept_first"]);
  const [personas, setPersonas] = useState(PERSONAS.map((p) => p.id));
  const [seeds, setSeeds] = useState(3);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);

  const toggle = (list: string[], set: (v: string[]) => void, id: string, on: boolean) =>
    set(on ? [...list, id] : list.filter((x) => x !== id));

  async function run() {
    setBusy(true);
    try {
      setResult(await api<Result>("/research/run", { method: "POST", json: { buyers, personas, seeds } }));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="מחקר" description="ניסוי השוואתי בין סוכני קנייה, לעבודה הסמינריונית" />
      <div className="space-y-6 p-8">
        <Alert>
          <Info className="size-4" />
          <AlertTitle>סימולציה על נתונים מומצאים</AlertTitle>
          <AlertDescription>
            האזור הזה נפרד מהמערכת האמיתית. הוא רץ על 20 פריטים ו-12 ספקים מומצאים (data/research), מול ספקים מדומים
            עם פרופילי התנהגות, ולא שולח שום מייל.
          </AlertDescription>
        </Alert>

        <Card>
          <CardHeader>
            <CardTitle>הגדרת ניסוי</CardTitle>
            <CardDescription>כל פריט רץ מול כל פרופיל ספק, בכמה חזרות</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-6 md:grid-cols-3">
            <div className="space-y-2">
              <Label>סוכני קנייה להשוואה</Label>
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
              <Label>פרופילי ספקים</Label>
              {PERSONAS.map((p) => (
                <label key={p.id} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={personas.includes(p.id)} onCheckedChange={(v) => toggle(personas, setPersonas, p.id, !!v)} />
                  {p.label}
                </label>
              ))}
            </div>
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label>חזרות</Label>
                <Input dir="ltr" type="number" min={1} max={20} value={seeds} onChange={(e) => setSeeds(Number(e.target.value))} />
              </div>
              <Button onClick={run} disabled={busy || !buyers.length || !personas.length} className="w-full">
                {busy ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
                {busy ? "מריץ..." : "הרץ ניסוי"}
              </Button>
              {buyers.includes("llm") && (
                <p className="text-xs text-[oklch(0.45_0.12_60)]">סוכן ה-LLM מבצע קריאה ל-API בכל סבב. התחילו עם חזרה אחת.</p>
              )}
            </div>
          </CardContent>
        </Card>

        {result ? (
          <>
            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle>לפי סוכן קונה</CardTitle>
                <CardDescription>{result.runs} תרחישים. מדד ההצלחה של התעשייה: עמידה במחיר המטרה ובזמן המטרה יחד.</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <ResultTable rows={result.by_buyer} />
              </CardContent>
            </Card>
            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle>לפי סוכן ופרופיל ספק</CardTitle>
                <CardDescription>השערה 3: הפער אמור לגדול מול ספקים קשוחים</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <ResultTable rows={result.by_buyer_persona} withPersona />
              </CardContent>
            </Card>
            <Conversations scenarios={result.scenarios} buyerLabel={BUYER_LABEL} personaLabel={PERSONA_LABEL} />
          </>
        ) : (
          <div className="flex items-center gap-3 rounded-xl border border-dashed p-8 text-sm text-muted-foreground">
            <FlaskConical className="size-5" />
            הריצו ניסוי כדי לראות תוצאות.
          </div>
        )}
      </div>
    </>
  );
}
