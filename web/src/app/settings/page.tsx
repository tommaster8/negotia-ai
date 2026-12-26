"use client";

import { useState } from "react";
import { Save, Mail, CheckCircle2, XCircle } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { localized, tr } from "@/lib/i18n";
import { api, useApi, type Status } from "@/lib/api";

type Settings = {
  sender: { org: string; name: string; signature: string };
  send_policy: {
    auto_send: boolean;
    daily_cap: number;
    min_gap_minutes: number;
    reminder_after_days: number;
    max_reminders: number;
    watch_interval_minutes: number;
    daily_summary_hour?: number;
  };
  banned_countries: string[];
  require_as9100: boolean;
  min_quality: number;
  max_suppliers_per_item: number;
  target_price_discount: number;
  red_line_markup: number;
  target_lead_time_buffer_days: number;
  decision_weights: Record<string, number>;
  max_rounds: number;
  escalation_zone_share: number;
  countries: string[];
};

const WEIGHT_LABEL: Record<string, string> = localized({ price: "מחיר", lead_time: "זמן אספקה", quality: "איכות", country_risk: "סיכון מדינה" });

function NumField({
  label,
  hint,
  value,
  onChange,
  step = 1,
  suffix,
}: {
  label: string;
  hint?: string;
  value: number;
  onChange: (v: number) => void;
  step?: number;
  suffix?: string;
}) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      <div className="flex items-center gap-2">
        <Input dir="ltr" type="number" step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="max-w-32" />
        {suffix && <span className="text-sm text-muted-foreground">{suffix}</span>}
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export default function SettingsPage() {
  const { data } = useApi<Settings>("/settings");
  if (!data)
    return (
      <div className="p-8">
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  return <SettingsForm initial={data} />;
}

function SettingsForm({ initial }: { initial: Settings }) {
  const { data: status } = useApi<Status>("/status");
  const [s, setS] = useState<Settings | null>(initial);
  const [busy, setBusy] = useState(false);

  const patch = (p: Partial<Settings>) => setS((x) => x && { ...x, ...p });
  const policy = (p: Partial<Settings["send_policy"]>) => setS((x) => x && { ...x, send_policy: { ...x.send_policy, ...p } });

  async function save() {
    if (!s) return;
    setBusy(true);
    try {
      const { countries: _c, ...body } = s;
      await api("/settings", { method: "PUT", json: body });
      toast.success(tr("ההגדרות נשמרו"));
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!s)
    return (
      <div className="p-8">
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );

  const weightSum = Object.values(s.decision_weights).reduce((a, b) => a + b, 0);

  return (
    <>
      <PageHeader
        title={tr("הגדרות")}
        description={tr("השולח, מה הסוכן רשאי לעשות לבד, והחוקים שהוא פועל לפיהם")}
        actions={
          <Button onClick={save} disabled={busy}>
            <Save className="size-4" />
            {tr("שמירה")}
          </Button>
        }
      />
      <div className="p-8">
        <Tabs defaultValue="sender" className="gap-6">
          <TabsList>
            <TabsTrigger value="sender">{tr("שולח ומייל")}</TabsTrigger>
            <TabsTrigger value="policy">{tr("אוטונומיה")}</TabsTrigger>
            <TabsTrigger value="rules">{tr("חוקי ספקים")}</TabsTrigger>
            <TabsTrigger value="limits">{tr("יעדים וגבולות")}</TabsTrigger>
          </TabsList>

          <TabsContent value="sender" className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>{tr("בשם מי נשלחים המיילים")}</CardTitle>
                <CardDescription>{tr("כך הספקים רואים אתכם. חייב להתאים למה שאושר לכם.")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-1.5">
                  <Label>{tr("ארגון")}</Label>
                  <Input value={s.sender.org} onChange={(e) => patch({ sender: { ...s.sender, org: e.target.value } })} />
                </div>
                <div className="space-y-1.5">
                  <Label>{tr("שם הקניין")}</Label>
                  <Input value={s.sender.name} onChange={(e) => patch({ sender: { ...s.sender, name: e.target.value } })} />
                </div>
                <div className="space-y-1.5">
                  <Label>{tr("חתימה")}</Label>
                  <Textarea dir="ltr" rows={3} value={s.sender.signature} onChange={(e) => patch({ sender: { ...s.sender, signature: e.target.value } })} />
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>{tr("חיבורים")}</CardTitle>
                <CardDescription>{tr("מוגדרים בקובץ ‎.env בשרת")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-sm">
                <div className="flex items-center gap-2">
                  {status?.email_configured ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-destructive" />}
                  <Mail className="size-4 text-muted-foreground" />
                  <span>{tr("תיבת מייל:")}</span>
                  <span className="font-mono" dir="ltr">
                    {status?.email ?? tr("לא מחוברת")}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {status?.llm_available ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-destructive" />}
                  <span>Claude:</span>
                  <span className="font-mono">{status?.llm_available ? status.model : tr("אין מפתח API")}</span>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="policy">
            <Card>
              <CardHeader>
                <CardTitle>{tr("מה הסוכן שולח לבד")}</CardTitle>
                <CardDescription>
                  {tr("הצעות נגד עד מחיר המטרה ותזכורות יוצאות אוטומטית. מייל ראשון לספק, סגירת עסקה, הצעה מעל מחיר המטרה ופרישה תמיד ממתינים לאישור.")}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
                <label className="flex items-center justify-between gap-4 rounded-xl border p-4 md:col-span-2 xl:col-span-3">
                  <div>
                    <div className="font-medium">{tr("שליחה אוטומטית")}</div>
                    <div className="text-sm text-muted-foreground">{tr("כשכבוי, כל מייל ממתין לאישור שלכם")}</div>
                  </div>
                  <Switch checked={s.send_policy.auto_send} onCheckedChange={(v) => policy({ auto_send: v })} />
                </label>
                <NumField label={tr("מכסה יומית")} value={s.send_policy.daily_cap} onChange={(v) => policy({ daily_cap: v })} suffix={tr("מיילים")} />
                <NumField
                  label={tr("מרווח מינימלי לאותו ספק")}
                  value={s.send_policy.min_gap_minutes}
                  onChange={(v) => policy({ min_gap_minutes: v })}
                  suffix={tr("דקות")}
                  hint={tr("כדי שהסוכן לא יענה תוך שניות")}
                />
                <NumField label={tr("תדירות בדיקת התיבה")} value={s.send_policy.watch_interval_minutes} onChange={(v) => policy({ watch_interval_minutes: v })} suffix={tr("דקות")} />
                <NumField label={tr("תזכורת אחרי")} value={s.send_policy.reminder_after_days} onChange={(v) => policy({ reminder_after_days: v })} suffix={tr("ימים בלי מענה")} />
                <NumField label={tr("מקסימום תזכורות")} value={s.send_policy.max_reminders} onChange={(v) => policy({ max_reminders: v })} hint={tr("אחריהן המשא ומתן נסגר")} />
                <NumField label={tr("סיכום יומי בטלגרם")} value={s.send_policy.daily_summary_hour ?? 8} onChange={(v) => policy({ daily_summary_hour: v })} suffix=":00" hint={tr("השעה שבה נשלח הסיכום")} />
                <NumField label={tr("מקסימום סבבים")} value={s.max_rounds} onChange={(v) => patch({ max_rounds: v })} />
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="rules">
            <Card>
              <CardHeader>
                <CardTitle>{tr("לאילו ספקים מותר לפנות")}</CardTitle>
                <CardDescription>{tr("הסינון רץ לפני כל משא ומתן, והסוכן לא פונה לספק שלא עומד בו")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="space-y-2">
                  <Label>{tr("מדינות אסורות")}</Label>
                  <div className="flex flex-wrap gap-3">
                    {s.countries.map((c) => (
                      <label key={c} className="flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm">
                        <Checkbox
                          checked={s.banned_countries.includes(c)}
                          onCheckedChange={(v) =>
                            patch({ banned_countries: v ? [...s.banned_countries, c] : s.banned_countries.filter((x) => x !== c) })
                          }
                        />
                        {c}
                      </label>
                    ))}
                  </div>
                </div>
                <div className="grid gap-6 md:grid-cols-3">
                  <label className="flex items-center justify-between gap-4 rounded-xl border p-4">
                    <span className="text-sm font-medium">{tr("חובת AS9100")}</span>
                    <Switch checked={s.require_as9100} onCheckedChange={(v) => patch({ require_as9100: v })} />
                  </label>
                  <NumField label={tr("איכות מינימלית")} value={s.min_quality} step={0.1} onChange={(v) => patch({ min_quality: v })} suffix={tr("מתוך 5")} />
                  <NumField label={tr("ספקים לכל פריט")} value={s.max_suppliers_per_item} onChange={(v) => patch({ max_suppliers_per_item: v })} />
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="limits" className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>{tr("ברירות מחדל לגבולות")}</CardTitle>
                <CardDescription>{tr("משמשות כשבפריט לא הוגדרו מחיר מטרה, קו אדום או זמן אספקה מטרה")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <NumField
                  label={tr("מחיר מטרה: הנחה ממחיר השוק")}
                  value={Math.round(s.target_price_discount * 100)}
                  onChange={(v) => patch({ target_price_discount: v / 100 })}
                  suffix="%"
                />
                <NumField
                  label={tr("קו אדום: תוספת על מחיר השוק")}
                  value={Math.round(s.red_line_markup * 100)}
                  onChange={(v) => patch({ red_line_markup: v / 100 })}
                  suffix="%"
                />
                <NumField
                  label={tr("זמן אספקה מטרה: מרווח לפני תאריך הגג")}
                  value={s.target_lead_time_buffer_days}
                  onChange={(v) => patch({ target_lead_time_buffer_days: v })}
                  suffix={tr("ימים")}
                />
                <NumField
                  label={tr("העברה לאישור כשהמחיר עובר")}
                  value={Math.round(s.escalation_zone_share * 100)}
                  onChange={(v) => patch({ escalation_zone_share: v / 100 })}
                  suffix={tr("% מהטווח בין היעד לקו האדום")}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>{tr("משקלי פונקציית ההחלטה")}</CardTitle>
                <CardDescription>{tr("איך משווים בין עסקאות מכמה ספקים (TOPSIS). הסכום צריך להיות 100%.")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {Object.entries(s.decision_weights).map(([k, v]) => (
                  <NumField
                    key={k}
                    label={WEIGHT_LABEL[k] ?? k}
                    value={Math.round(v * 100)}
                    onChange={(n) => patch({ decision_weights: { ...s.decision_weights, [k]: n / 100 } })}
                    suffix="%"
                  />
                ))}
                <p className={`text-sm ${Math.abs(weightSum - 1) > 0.001 ? "text-destructive" : "text-muted-foreground"}`}>
                  {tr("סה״כ:")} {Math.round(weightSum * 100)}%
                </p>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </>
  );
}
