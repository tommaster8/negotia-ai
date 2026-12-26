"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import {
  LayoutDashboard,
  Inbox,
  Handshake,
  Package,
  Building2,
  BookOpen,
  FlaskConical,
  Network,
  Settings,
  Mail,
  RefreshCw,
  PauseCircle,
  Plane,
} from "lucide-react";
import { toast } from "sonner";

import { tr } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { api, useApi, type Status } from "@/lib/api";
import { relTime } from "@/lib/format";
import { LanguageSwitch } from "@/components/language";
import { Switch } from "@/components/ui/switch";

const NAV = [
  { href: "/", label: "לוח בקרה", icon: LayoutDashboard },
  { href: "/approvals", label: "ממתין לאישור", icon: Inbox, badge: "pending" as const },
  { href: "/negotiations", label: "משאים ומתנים", icon: Handshake, badge: "attention" as const },
  { href: "/items", label: "פריטים", icon: Package },
  { href: "/suppliers", label: "ספקים", icon: Building2 },
];
const NAV_BOTTOM = [
  { href: "/memory", label: "זיכרון ספקים", icon: Network },
  { href: "/report-graph", label: "גרף הדוח", icon: BookOpen },
  { href: "/research", label: "מחקר", icon: FlaskConical },
  { href: "/settings", label: "הגדרות", icon: Settings },
];

type Counts = { counts: { pending_approval: number; needs_attention: number } };

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { data: status, reload: reloadStatus } = useApi<Status>("/status", 30000);
  const { data: dash, reload: reloadCounts } = useApi<Counts>("/dashboard", 30000);
  const [checking, setChecking] = useState(false);

  const badge = (kind?: "pending" | "attention") => {
    if (!kind || !dash) return 0;
    return kind === "pending" ? dash.counts.pending_approval : dash.counts.needs_attention;
  };

  async function checkInbox() {
    setChecking(true);
    try {
      const r = await api<{ processed: number }>("/inbox/check", { method: "POST" });
      toast.success(r.processed ? tr("עובדו {processed} תשובות חדשות", { processed: r.processed }) : tr("אין מיילים חדשים"));
      reloadCounts();
      reloadStatus();
      window.dispatchEvent(new Event("negotia:refresh"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setChecking(false);
    }
  }

  async function togglePause(paused: boolean) {
    try {
      await api("/pause", { method: "POST", json: { paused } });
      toast(paused ? tr("השליחה האוטומטית מושהית") : tr("השליחה האוטומטית חודשה"));
      reloadStatus();
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  const link = (n: (typeof NAV)[number]) => {
    const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
    const count = badge(n.badge);
    return (
      <Link
        key={n.href}
        href={n.href}
        className={cn(
          "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
          active
            ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
            : "text-sidebar-foreground/75 hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground",
        )}
      >
        <n.icon className="size-4" />
        <span className="flex-1">{tr(n.label)}</span>
        {count > 0 && (
          <span
            className={cn(
              "min-w-5 rounded-full px-1.5 text-center text-xs font-semibold tabular-nums",
              n.badge === "pending" ? "bg-peach text-sidebar-primary-foreground" : "bg-warning text-black/80",
            )}
          >
            {count}
          </span>
        )}
      </Link>
    );
  };

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-64 shrink-0 flex-col bg-sidebar text-sidebar-foreground print:hidden">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="flex size-8 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground">
            <Plane className="size-4 -rotate-45" />
          </div>
          <div>
            <div className="text-sm font-semibold leading-tight">Negotia</div>
            <div className="text-xs text-sidebar-foreground/60">{tr("רכש פריטי מדף")}</div>
          </div>
          <LanguageSwitch />
        </div>

        <nav className="flex flex-1 flex-col gap-0.5 px-3">
          {NAV.map(link)}
          <div className="my-3 border-t border-sidebar-border" />
          {NAV_BOTTOM.map(link)}
        </nav>

        <div className="m-3 space-y-3 rounded-xl bg-sidebar-accent/50 p-3 text-xs">
          <div className="flex items-center gap-2">
            <Mail className="size-3.5 shrink-0" />
            {status?.email_configured ? (
              <span className="truncate font-mono" dir="ltr">
                {status.email}
              </span>
            ) : (
              <span className="text-warning">{tr("תיבת המייל לא מחוברת")}</span>
            )}
          </div>
          <div className="flex items-center justify-between text-sidebar-foreground/70">
            <span>{tr("בדיקה אחרונה:")} {relTime(status?.watcher.last_check)}</span>
            <span className="tabular-nums">
              {status?.sent_today ?? 0}/{status?.daily_cap ?? 0} {tr("היום")}
            </span>
          </div>
          {status?.watcher.last_error && (
            <div className="rounded-md bg-destructive/20 p-1.5 text-destructive-foreground">{tr(status.watcher.last_error)}</div>
          )}
          <button
            onClick={checkInbox}
            disabled={checking || !status?.email_configured}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-sidebar-primary px-3 py-1.5 font-medium text-sidebar-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <RefreshCw className={cn("size-3.5", checking && "animate-spin")} />
            {tr("בדוק תיבת דואר")}
          </button>
          <label className="flex cursor-pointer items-center justify-between">
            <span className="flex items-center gap-1.5">
              <PauseCircle className="size-3.5" />
              {tr("השהיית שליחה אוטומטית")}
            </span>
            <Switch checked={!!status?.paused} onCheckedChange={(v) => togglePause(v)} size="sm" />
          </label>
        </div>
      </aside>

      <main className="min-w-0 flex-1">{children}</main>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 border-b bg-card px-8 py-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed bg-card px-6 py-14 text-center">
      <div className="flex size-11 items-center justify-center rounded-full bg-muted">
        <Icon className="size-5 text-muted-foreground" />
      </div>
      <div>
        <div className="font-medium">{title}</div>
        {description && <p className="mx-auto mt-1 max-w-md text-sm text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}
