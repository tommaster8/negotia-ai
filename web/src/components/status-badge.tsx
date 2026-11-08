import { CheckCircle2, CircleDot, AlertTriangle, MinusCircle } from "lucide-react";

import { cn } from "@/lib/utils";
import { STATUS } from "@/lib/format";
import type { NegotiationStatus } from "@/lib/api";

const TONE = {
  info: "bg-info/10 text-info ring-info/20",
  warning: "bg-warning/15 text-[oklch(0.45_0.12_60)] ring-warning/30",
  success: "bg-success/10 text-success ring-success/20",
  muted: "bg-muted text-muted-foreground ring-border",
};

const ICON = { info: CircleDot, warning: AlertTriangle, success: CheckCircle2, muted: MinusCircle };

export function StatusBadge({ status, className }: { status: NegotiationStatus; className?: string }) {
  const s = STATUS[status] ?? STATUS.closed;
  const Icon = ICON[s.tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap",
        TONE[s.tone],
        className,
      )}
    >
      <Icon className="size-3" />
      {s.label}
    </span>
  );
}

export function Tone({
  tone,
  children,
  className,
}: {
  tone: keyof typeof TONE;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap",
        TONE[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
