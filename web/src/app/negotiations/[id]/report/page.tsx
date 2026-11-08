"use client";

import Link from "next/link";
import { use } from "react";
import { ArrowRight, Printer } from "lucide-react";

import { OfferChart } from "@/components/offer-chart";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi, type Message, type Negotiation, type Offer } from "@/lib/api";
import { ACTION_LABEL, CATEGORY_LABEL, STATUS, dateTime, money, offerText } from "@/lib/format";

type ReportMessage = Message & { approval_reason?: string };
type ComparisonRow = {
  id: number;
  tag: string;
  supplier_name: string;
  status: Negotiation["status"];
  offer: Offer | null;
  agreed: boolean;
  score: number | null;
};
type Report = Omit<Negotiation, "messages"> & {
  messages: ReportMessage[];
  rejected_drafts: { id: number; action: string; offer: Offer | null; reason: string; created_at: string; body: string }[];
  supplier: { supplier_id: string; name: string; country: string; kind: string; quality: number; as9100: boolean } | null;
  comparison: { final: boolean; rows: ComparisonRow[]; explanation: string; weights: Record<string, number> };
  policy: { max_rounds: number; escalation_zone_share: number };
  generated_at: string;
};

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="break-inside-avoid-page space-y-3">
      <h2 className="border-b pb-1.5 text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-8 gap-y-1.5 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-dashed py-1">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="text-end font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function change(from: number, to: number): string {
  const p = (to / from - 1) * 100;
  return `${p > 0 ? "+" : ""}${p.toFixed(1)}%`;
}

export default function ReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: r, error } = useApi<Report>(`/negotiations/${id}/report`);

  if (error) return <div className="p-8 text-destructive">{error}</div>;
  if (!r)
    return (
      <div className="mx-auto max-w-4xl space-y-4 p-8">
        <Skeleton className="h-24 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );

  const item = r.item;
  const offers = r.messages.filter((m) => m.offer);
  const firstQuote = offers.find((m) => m.direction === "in")?.offer;
  const agreed = r.comparison.rows.find((x) => x.id === r.id && x.agreed)?.offer;
  const lastSupplier = r.last_supplier_offer;

  return (
    <div className="bg-muted/40 print:bg-white">
      <div className="mx-auto flex max-w-4xl items-center justify-between px-8 pt-6 print:hidden">
        <Link href={`/negotiations/${r.id}`} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
          <ArrowRight className="size-4" />
          חזרה למשא ומתן
        </Link>
        <Button onClick={() => window.print()}>
          <Printer className="size-4" />
          הדפסה / שמירה כ-PDF
        </Button>
      </div>

      <article className="mx-auto my-6 max-w-4xl space-y-8 rounded-xl bg-card p-10 shadow-sm ring-1 ring-border print:my-0 print:max-w-none print:rounded-none print:p-0 print:shadow-none print:ring-0">
        <header className="space-y-1">
          <div className="text-xs text-muted-foreground">Negotia · פרוטוקול משא ומתן</div>
          <h1 className="text-2xl font-semibold">
            {r.tag} · {r.supplier_name}
          </h1>
          <div className="text-sm text-muted-foreground">
            {item ? `${item.sku} · ${item.description}` : r.sku} · סטטוס: {STATUS[r.status].label} · הופק {dateTime(r.generated_at)}
          </div>
        </header>

        <Section title="תוצאה בקצרה">
          <Facts
            rows={[
              ["הצעה ראשונה של הספק", <span key="a" className="font-mono">{offerText(firstQuote)}</span>],
              [
                agreed ? "התנאים שסוכמו" : "הצעת הספק האחרונה",
                <span key="b" className="font-mono">{offerText(agreed ?? lastSupplier)}</span>,
              ],
              [
                "שינוי מול ההצעה הראשונה",
                firstQuote && (agreed ?? lastSupplier) ? change(firstQuote.unit_price, (agreed ?? lastSupplier)!.unit_price) : "—",
              ],
              [
                "מול מחיר המטרה",
                item && (agreed ?? lastSupplier) ? change(item.target_price, (agreed ?? lastSupplier)!.unit_price) : "—",
              ],
              ["סבבים", `${r.round} מתוך ${r.policy.max_rounds}`],
              ["הודעות", `${r.messages.length} (${r.messages.filter((m) => m.direction === "out" && m.auto).length} נשלחו אוטומטית)`],
            ]}
          />
          {r.note && <p className="text-sm text-muted-foreground">הערה: {r.note}</p>}
        </Section>

        <div className="grid gap-8 md:grid-cols-2 print:grid-cols-2">
          {item && (
            <Section title="הפריט והגבולות">
              <Facts
                rows={[
                  ["מק״ט", <span key="s" className="font-mono">{item.sku}</span>],
                  ["קטגוריה", CATEGORY_LABEL[item.category] ?? item.category],
                  ["כמות", item.quantity.toLocaleString()],
                  ["מחיר שוק ממוצע", money(item.avg_price)],
                  ["מחיר מטרה", money(item.target_price)],
                  ["קו אדום", money(item.red_line_price)],
                  ["זמן אספקה מטרה", `${item.target_lead_time_days} ימים`],
                  ["עד תאריך הגג", `${item.days_left} ימים`],
                ]}
              />
            </Section>
          )}
          <Section title="הספק">
            <Facts
              rows={[
                ["שם", r.supplier?.name ?? r.supplier_id],
                ["מדינה", r.supplier?.country ?? "—"],
                ["סוג", r.supplier?.kind === "manufacturer" ? "יצרן" : "מפיץ"],
                ["ציון איכות", r.supplier?.quality ?? "—"],
                ["AS9100", r.supplier ? (r.supplier.as9100 ? "כן" : "לא") : "—"],
                ["מייל", <span key="e" dir="ltr" className="font-mono text-xs">{r.supplier_email}</span>],
                ["נפתח", dateTime(r.created_at)],
              ]}
            />
          </Section>
        </div>

        {item && (
          <Section title="מהלך ההצעות">
            <OfferChart messages={r.messages} item={item} />
          </Section>
        )}

        <Section title="שרשור ההודעות">
          <ol className="space-y-4">
            {r.messages.map((m, i) => {
              const ours = m.direction === "out";
              return (
                <li key={m.id} className="break-inside-avoid space-y-1.5 border-s-2 ps-4" style={{ borderColor: ours ? "var(--series-buyer)" : "var(--series-supplier)" }}>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    <span className="font-semibold text-foreground">
                      #{i + 1} {ours ? "הסוכן" : r.supplier_name}
                    </span>
                    <span>{dateTime(m.created_at)}</span>
                    {m.action && <span>{ACTION_LABEL[m.action] ?? m.action}</span>}
                    {m.offer && <span className="font-mono text-foreground">{offerText(m.offer)}</span>}
                    {ours && (
                      <span>
                        {m.auto ? "נשלח אוטומטית" : `נשלח באישור קניין${m.approval_reason ? ` (${m.approval_reason})` : ""}`}
                      </span>
                    )}
                    {!ours && m.extraction && (
                      <span>
                        חילוץ: {String(m.extraction.action)}, ביטחון {String(m.extraction.confidence)}
                      </span>
                    )}
                  </div>
                  <div dir="ltr" className="whitespace-pre-wrap text-start text-sm leading-relaxed">
                    {m.body}
                  </div>
                </li>
              );
            })}
            {r.messages.length === 0 && <li className="text-sm text-muted-foreground">לא נשלחו הודעות.</li>}
          </ol>
        </Section>

        {r.rejected_drafts.length > 0 && (
          <Section title="טיוטות שנדחו על ידי הקניין">
            <ul className="space-y-1 text-sm">
              {r.rejected_drafts.map((d) => (
                <li key={d.id}>
                  {dateTime(d.created_at)} · {ACTION_LABEL[d.action] ?? d.action} {d.offer && <span className="font-mono">{offerText(d.offer)}</span>}
                  {d.reason && <span className="text-muted-foreground"> · {d.reason}</span>}
                </li>
              ))}
            </ul>
          </Section>
        )}

        <Section title="פונקציית ההחלטה: השוואת ספקים לפריט">
          <p className="text-sm text-muted-foreground">
            {r.comparison.final
              ? "דירוג TOPSIS של העסקאות שנסגרו עבור הפריט."
              : "עוד לא נסגרה עסקה. זהו דירוג ביניים של ההצעות שעל השולחן, והוא עשוי להשתנות."}{" "}
            משקלות:{" "}
            {Object.entries(r.comparison.weights)
              .map(([k, v]) => `${k} ${Math.round(v * 100)}%`)
              .join(" · ")}
          </p>
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-start text-xs text-muted-foreground">
                <th className="py-1.5 text-start font-medium">משא ומתן</th>
                <th className="py-1.5 text-start font-medium">ספק</th>
                <th className="py-1.5 text-start font-medium">סטטוס</th>
                <th className="py-1.5 text-start font-medium">הצעה</th>
                <th className="py-1.5 text-end font-medium">ציון</th>
              </tr>
            </thead>
            <tbody>
              {r.comparison.rows.map((x) => (
                <tr key={x.id} className={`border-b border-dashed ${x.id === r.id ? "font-semibold" : ""}`}>
                  <td className="py-1.5 font-mono text-xs">{x.tag}</td>
                  <td className="py-1.5">{x.supplier_name}</td>
                  <td className="py-1.5">{STATUS[x.status].label}</td>
                  <td className="py-1.5 font-mono text-xs">
                    {offerText(x.offer)}
                    {x.agreed ? " (סוכם)" : ""}
                  </td>
                  <td className="py-1.5 text-end font-mono">{x.score != null ? x.score.toFixed(2) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {r.comparison.explanation && (
            <div className="space-y-1 rounded-lg bg-muted/60 p-3 text-sm print:bg-transparent print:p-0">
              {r.comparison.explanation.split("\n").map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
          )}
        </Section>

        <Section title="איך הסוכן מחליט">
          <ul className="list-disc space-y-1 ps-5 text-sm leading-relaxed">
            <li>
              ההצעות נקבעות בקוד ולא על ידי מודל השפה: פונקציית ויתור תלוית-זמן על מחיר וזמן אספקה (Faratin, Sierra &amp; Jennings,
              1998), משולבת עם tit-for-tat יחסי על המחיר. Claude רק מנסח את הטקסט וקורא את תשובות הספק.
            </li>
            <li>מחיר המטרה הוא תקרה לרוב המשא ומתן; הטווח עד הקו האדום נפתח רק בשני הסבבים האחרונים.</li>
            <li>כשספק אחר הציע תנאים טובים יותר, הסוכן מציין את ההצעה האמיתית (בלי שם הספק) ולא מקבל הצעה גרועה ממנה.</li>
            <li>שכבת הגנה בקוד חוסמת כל הצעה או קבלה מעל הקו האדום או אחרי תאריך הגג.</li>
            <li>
              מייל ראשון לספק, קבלת הצעה, הצעה מעל מחיר המטרה, פרישה, ואזכור ראשון של מתחרה עוברים לאישור קניין. עסקה במחיר שאוכל
              יותר מ-{Math.round(r.policy.escalation_zone_share * 100)}% מהטווח שבין המטרה לקו האדום מסומנת לבדיקה נוספת.
            </li>
            <li>ההחלטה הסופית ואישור ההזמנה אצל הקניין.</li>
          </ul>
        </Section>
      </article>
    </div>
  );
}
