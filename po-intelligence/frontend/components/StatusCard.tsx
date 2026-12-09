import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

type StatusCardProps = {
  title: string;
  value: string;
  detail?: ReactNode;
  ok?: boolean;
};

export function StatusCard({ title, value, detail, ok }: StatusCardProps) {
  return (
    <div className="border border-[var(--line)] bg-white/80 px-5 py-4 backdrop-blur">
      <p className="text-xs uppercase tracking-[0.14em] text-[var(--muted)]">{title}</p>
      <p
        className={cn(
          "mt-2 font-display text-2xl",
          ok === false ? "text-red-700" : ok === true ? "text-brand-700" : "text-[var(--ink)]"
        )}
      >
        {value}
      </p>
      {detail ? <p className="mt-1 text-sm text-[var(--muted)]">{detail}</p> : null}
    </div>
  );
}
