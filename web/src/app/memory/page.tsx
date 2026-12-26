"use client";

import { useEffect, useMemo, useState } from "react";
import { ExternalLink, Info, Loader2, Network, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/app-shell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { localized, tr } from "@/lib/i18n";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Fact = {
  id: string;
  supplier_id: string;
  relation: string;
  value: number | string | null;
  text: string;
  category: string;
  source: string;
  valid_at: number;
  invalid_at: number | null;
};
type MemoryData = {
  backend: string;
  seed: number;
  persona: string | null;
  items: { sku: string; description: string; category: string }[];
  suppliers: { supplier_id: string; name: string; kind: string; country: string }[];
  facts: Fact[];
};

const CATEGORY: Record<string, string> = localized({ hardware: "חומרה", chemical: "כימיקלים" });
const KIND: Record<string, string> = localized({ distributor: "מפיץ", manufacturer: "יצרן" });
const PERSONAS = localized([
  { id: "market", label: "ההתנהגות של כל ספק" },
  { id: "tough", label: "כולם קשוחים" },
  { id: "balanced", label: "כולם מאוזנים" },
  { id: "flexible", label: "כולם גמישים" },
  { id: "slow", label: "כולם איטיים" },
]);

function signed(v: number, unit = "%") {
  const r = Math.round(v * 10) / 10;
  return `${r > 0 ? "+" : ""}${r}${unit}`;
}

/** The fact in Hebrew, from its relation and value (the stored text is English, for the council). */
function factText(f: Fact): React.ReactNode {
  const v = Number(f.value);
  const n = (s: string) => <span dir="ltr" className="font-mono text-xs">{s}</span>;
  switch (f.relation) {
    case "opening_vs_avg":
      return <>{tr("פתח ב-")}{n(signed(v))} {tr("מהמחיר הממוצע בשוק")}</>;
    case "lead_vs_need":
      return <>{tr("זמן אספקה ראשון:")} {n(signed(v, ""))} {tr("ימים ביחס למועד הנדרש")}</>;
    case "final_vs_avg":
      return <>{tr("נסגר ב-")}{n(signed(v))} {tr("מהמחיר הממוצע")}</>;
    case "rounds_used":
      return <>{tr("נסגר אחרי")} {v} {tr("סבבים@lower")}</>;
    case "no_deal":
      return <>{tr("בלי עסקה, המשא ומתן הסתיים בסבב")} {v}</>;
    case "concession_style":
      return (
        <>
          {v < 1 ? tr("מחזיק חזק ומוותר מאוחר") : v > 1 ? tr("מוותר מוקדם") : tr("מוותר בקצב קבוע")} ({n(`β=${v}`)})
        </>
      );
    case "reacts_to_competition":
      return v > 0.05 ? <>{tr("ירד")} {n(`${Math.round(v * 10) / 10}%`)} {tr("אחרי ששמע על הצעה מתחרה")}</> : <>{tr("לא ירד אחרי ששמע על הצעה מתחרה")}</>;
    default:
      return f.text;
  }
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-xl bg-muted/50 px-4 py-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
    </div>
  );
}

/** Suppliers on the sides, categories in the middle; line width = facts known up to time t. */
function Graph({
  data,
  facts,
  t,
  selected,
  onSelect,
}: {
  data: MemoryData;
  facts: Fact[];
  t: number;
  selected: string;
  onSelect: (id: string) => void;
}) {
  const cats = [...new Set(data.items.map((i) => i.category))];
  const left = data.suppliers.filter((s) => s.kind === "manufacturer");
  const right = data.suppliers.filter((s) => s.kind !== "manufacturer");
  const H = Math.max(260, Math.max(left.length, right.length) * 70 + 20);
  const pos: Record<string, [number, number]> = {};
  const spread = (list: typeof left, x: number) =>
    list.forEach((s, i) => (pos[s.supplier_id] = [x, ((i + 0.5) * H) / list.length]));
  spread(right, 560);
  spread(left, 120);
  const catPos: Record<string, [number, number]> = {};
  cats.forEach((c, i) => (catPos[c] = [340, ((i + 0.5) * H) / cats.length]));

  return (
    <svg viewBox={`0 0 680 ${H}`} className="w-full" role="img" aria-label={tr("ספקים וקטגוריות בזיכרון")}>
      {data.suppliers.flatMap((s) =>
        cats.map((c) => {
          const n = facts.filter((f) => f.supplier_id === s.supplier_id && f.category === c).length;
          if (!n) return null;
          const [x1, y1] = pos[s.supplier_id];
          const [x2, y2] = catPos[c];
          const toRight = x1 > 340;
          return (
            <line
              key={s.supplier_id + c}
              x1={toRight ? x1 - 68 : x1 + 68}
              y1={y1}
              x2={toRight ? x2 + 62 : x2 - 62}
              y2={y2}
              className="stroke-primary"
              strokeOpacity={selected === s.supplier_id ? 0.8 : 0.25}
              strokeWidth={Math.min(9, 0.8 + n / 8)}
            />
          );
        }),
      )}
      {cats.map((c) => (
        <g key={c}>
          <rect x={catPos[c][0] - 62} y={catPos[c][1] - 22} width={124} height={44} rx={8} className="fill-muted stroke-border" />
          <text x={catPos[c][0]} y={catPos[c][1]} textAnchor="middle" dominantBaseline="central" className="fill-foreground text-sm font-medium">
            {CATEGORY[c] ?? c}
          </text>
        </g>
      ))}
      {data.suppliers.map((s) => {
        const [x, y] = pos[s.supplier_id];
        const known = facts.some((f) => f.supplier_id === s.supplier_id);
        const fresh = facts.some((f) => f.supplier_id === s.supplier_id && f.valid_at === t - 1);
        const sel = selected === s.supplier_id;
        return (
          <g key={s.supplier_id} className="cursor-pointer" opacity={known ? 1 : 0.35} onClick={() => onSelect(s.supplier_id)}>
            <rect
              x={x - 68}
              y={y - 26}
              width={136}
              height={52}
              rx={8}
              className={cn(sel ? "fill-primary/10 stroke-primary" : "fill-card stroke-border")}
              strokeWidth={sel ? 2 : fresh ? 1.5 : 1}
              strokeDasharray={fresh && !sel ? "4 3" : undefined}
            />
            <text x={x} y={y - 8} textAnchor="middle" dominantBaseline="central" className="fill-foreground text-sm font-semibold">
              {s.supplier_id}
            </text>
            <text x={x} y={y + 12} textAnchor="middle" dominantBaseline="central" className="fill-muted-foreground text-xs">
              {KIND[s.kind] ?? s.kind}, {s.country}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function FactRow({ f, t, items }: { f: Fact; t: number; items: MemoryData["items"] }) {
  const old = f.invalid_at !== null && f.invalid_at < t;
  const item = items[f.valid_at];
  return (
    <TableRow className={cn(old && "text-muted-foreground")}>
      <TableCell className="w-28">
        {old ? (
          <Badge variant="secondary">{tr("הוחלף בפריט")} {(f.invalid_at ?? 0) + 1}</Badge>
        ) : (
          <Badge className="bg-[oklch(0.93_0.06_150)] text-[oklch(0.38_0.1_150)]">{tr("בתוקף")}</Badge>
        )}
      </TableCell>
      <TableCell className={cn(old && "line-through")}>{factText(f)}</TableCell>
      <TableCell className="text-xs text-muted-foreground">{CATEGORY[f.category] ?? f.category}</TableCell>
      <TableCell className="text-xs text-muted-foreground">
        {tr("פריט")} {f.valid_at + 1}
        {item && (
          <span dir="ltr" className="block truncate font-mono">
            {item.sku}
          </span>
        )}
      </TableCell>
      <TableCell dir="ltr" className="text-end font-mono text-xs text-muted-foreground">
        {f.id}
      </TableCell>
    </TableRow>
  );
}

export default function MemoryPage() {
  const [data, setData] = useState<MemoryData | null>(null);
  const [busy, setBusy] = useState(false);
  const [t, setT] = useState(0);
  const [selected, setSelected] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [persona, setPersona] = useState("market");
  const [seed, setSeed] = useState(0);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Fact[] | null>(null);
  const [searching, setSearching] = useState(false);

  function show(d: MemoryData) {
    setData(d);
    setT(d.items.length);
    setSelected((s) => (d.suppliers.some((x) => x.supplier_id === s) ? s : d.suppliers[0]?.supplier_id ?? ""));
    setHits(null);
  }

  useEffect(() => {
    api<MemoryData>("/memory").then(show).catch((e) => toast.error((e as Error).message));
  }, []);

  async function rebuild() {
    setBusy(true);
    try {
      show(await api<MemoryData>("/memory/build", { method: "POST", json: { seed, persona: persona === "market" ? null : persona } }));
      toast.success(tr("הזיכרון נבנה מחדש"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    try {
      const r = await api<{ results: Fact[] }>(`/memory/search?q=${encodeURIComponent(query)}&history=${showHistory}`);
      setHits(r.results);
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setSearching(false);
    }
  }

  const visible = useMemo(() => (data ? data.facts.filter((f) => f.valid_at < t) : []), [data, t]);
  const isOld = (f: Fact) => f.invalid_at !== null && f.invalid_at < t;
  const mine = visible
    .filter((f) => f.supplier_id === selected && (showHistory || !isOld(f)))
    .sort((a, b) => Number(isOld(a)) - Number(isOld(b)) || b.valid_at - a.valid_at);
  const supplier = data?.suppliers.find((s) => s.supplier_id === selected);
  const negotiations = new Set(visible.map((f) => f.source)).size;

  return (
    <>
      <PageHeader
        title={tr("זיכרון ספקים")}
        description={tr("מה הסוכן למד על כל ספק, שמור ב-Graphiti. המועצה קוראת מכאן לפני כל משא ומתן.")}
        actions={
          <>
            <Select
              items={PERSONAS.map((p) => ({ value: p.id, label: p.label }))}
              value={persona}
              onValueChange={(v) => v && setPersona(v as string)}
            >
              <SelectTrigger className="w-52">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {PERSONAS.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input dir="ltr" type="number" min={0} max={99} value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="w-20" aria-label="seed" />
            <Button variant="outline" onClick={rebuild} disabled={busy}>
              {busy ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
              {tr("בנה מחדש")}
            </Button>
          </>
        }
      />
      <div className="space-y-6 p-8">
        <Alert>
          <Info className="size-4" />
          <AlertTitle>{tr("זיכרון שנבנה מהסימולציה")}</AlertTitle>
          <AlertDescription>
            {tr("הזיכרון נבנה ממעבר אחד של הסוכן על 20 הפריטים המומצאים, מול הספקים המדומים. העובדות נכתבות בקוד מתוצאות המשא ומתן, בלי מודל שפה ובלי עלות, ונשמרות ב-Graphiti על מסד הגרף Kuzu. עובדה ישנה לא נמחקת: היא מסומנת כ\"הוחלפה\".")}
          </AlertDescription>
        </Alert>

        {!data ? (
          <div className="flex items-center gap-3 rounded-xl border border-dashed p-8 text-sm text-muted-foreground">
            <Loader2 className="size-5 animate-spin" />
            {tr("בונה את הזיכרון...")}
          </div>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-4">
              <Stat label={tr("עובדות בתוקף")} value={visible.filter((f) => !isOld(f)).length} />
              <Stat label={tr("עובדות שהוחלפו")} value={visible.filter(isOld).length} />
              <Stat label={tr("משאים ומתנים שנרשמו")} value={negotiations} />
              <Stat label={tr("ספקים")} value={data.suppliers.length} />
            </div>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Network className="size-4" />
                  {tr("הגרף")}
                  <a
                    href="/api/memory/graphify"
                    target="_blank"
                    rel="noreferrer"
                    className={buttonVariants({ variant: "outline", size: "sm", className: "ms-auto" })}
                  >
                    <ExternalLink className="size-4" />
                    {tr("פתח ב-Graphify")}
                  </a>
                </CardTitle>
                <CardDescription>
                  {tr("עובי הקו הוא מספר העובדות על הספק בקטגוריה. מסגרת מקווקוות: נוספו עובדות בפריט האחרון. לחצו על ספק.")}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center gap-3">
                  <Label htmlFor="t" className="whitespace-nowrap text-muted-foreground">
                    {tr("הזיכרון אחרי פריט")}
                  </Label>
                  <input
                    id="t"
                    type="range"
                    min={1}
                    max={data.items.length}
                    step={1}
                    value={t}
                    onChange={(e) => setT(Number(e.target.value))}
                    className="flex-1 accent-primary"
                  />
                  <span className="w-6 text-center font-semibold tabular-nums">{t}</span>
                </div>
                {data.items[t - 1] && (
                  <p className="text-xs text-muted-foreground">
                    {tr("פריט")} {t}: <span dir="ltr">{data.items[t - 1].description}</span> ({CATEGORY[data.items[t - 1].category]})
                  </p>
                )}
                <Graph data={data} facts={visible} t={t} selected={selected} onSelect={setSelected} />
              </CardContent>
            </Card>

            <Card className="overflow-hidden">
              <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
                <div>
                  <CardTitle>
                    {selected} {supplier && <span className="font-normal text-muted-foreground">· {supplier.name}</span>}
                  </CardTitle>
                  <CardDescription>{tr("זה מה שאנליסט הספקים במועצה רואה על הספק הזה, עם מזהה לכל עובדה.")}</CardDescription>
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={showHistory} onCheckedChange={setShowHistory} />
                  {tr("הצג עובדות שהוחלפו")}
                </label>
              </CardHeader>
              <CardContent className="p-0">
                {mine.length ? (
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/40">
                        <TableHead>{tr("מצב")}</TableHead>
                        <TableHead>{tr("העובדה")}</TableHead>
                        <TableHead>{tr("קטגוריה")}</TableHead>
                        <TableHead>{tr("מקור")}</TableHead>
                        <TableHead className="text-end">{tr("מזהה")}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {mine.map((f) => (
                        <FactRow key={f.id} f={f} t={t} items={data.items} />
                      ))}
                    </TableBody>
                  </Table>
                ) : (
                  <p className="px-6 pb-6 text-sm text-muted-foreground">{tr("עוד אין עובדות על הספק הזה בנקודת הזמן הזו.")}</p>
                )}
              </CardContent>
            </Card>

            <Card className="overflow-hidden">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Search className="size-4" />
                  {tr("חיפוש בזיכרון")}
                </CardTitle>
                <CardDescription>
                  {tr("החיפוש המשולב של Graphiti: מילות מפתח ווקטורים. הוא רץ על נוסח העובדות באנגלית, כפי שהמועצה מקבלת אותן.")}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <form onSubmit={search} className="flex gap-2">
                  <Input dir="ltr" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="competing offer" />
                  <Button type="submit" disabled={searching || !query.trim()}>
                    {searching ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
                    {tr("חפש")}
                  </Button>
                </form>
                {hits &&
                  (hits.length ? (
                    <Table>
                      <TableBody>
                        {hits.map((f) => (
                          <TableRow key={f.id}>
                            <TableCell className="w-16 font-medium">{f.supplier_id}</TableCell>
                            <TableCell>{factText(f)}</TableCell>
                            <TableCell className="text-xs text-muted-foreground">{tr("פריט")} {f.valid_at + 1}</TableCell>
                            <TableCell dir="ltr" className="text-end font-mono text-xs text-muted-foreground">
                              {f.id}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  ) : (
                    <p className="text-sm text-muted-foreground">{tr("לא נמצאו עובדות. נסו מילים באנגלית, כמו opened או walked away.")}</p>
                  ))}
              </CardContent>
            </Card>
          </>
        )}
      </div>
    </>
  );
}
