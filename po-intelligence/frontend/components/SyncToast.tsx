"use client";

import { useEffect } from "react";
import { CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";

export type SyncToastTone = "info" | "progress" | "success" | "error";

export type SyncToastItem = {
  id: string;
  tone: SyncToastTone;
  title: string;
  body?: string;
  sticky?: boolean;
};

const toneStyles: Record<SyncToastTone, string> = {
  info: "border-sky-200 bg-white text-slate-900",
  progress: "border-amber-200 bg-amber-50 text-amber-950",
  success: "border-emerald-200 bg-emerald-50 text-emerald-950",
  error: "border-rose-200 bg-rose-50 text-rose-950",
};

function ToneIcon({ tone }: { tone: SyncToastTone }) {
  if (tone === "progress") return <Loader2 className="h-4 w-4 shrink-0 animate-spin text-amber-700" />;
  if (tone === "success") return <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />;
  if (tone === "error") return <XCircle className="h-4 w-4 shrink-0 text-rose-700" />;
  return <Info className="h-4 w-4 shrink-0 text-sky-700" />;
}

export function SyncToastStack({
  items,
  onDismiss,
}: {
  items: SyncToastItem[];
  onDismiss: (id: string) => void;
}) {
  // Auto-dismiss non-sticky toasts so they don't linger at the edge of the screen
  useEffect(() => {
    const timers = items
      .filter((t) => !t.sticky)
      .map((t) =>
        window.setTimeout(() => onDismiss(t.id), t.tone === "success" ? 8000 : 10000)
      );
    return () => {
      for (const id of timers) window.clearTimeout(id);
    };
  }, [items, onDismiss]);

  if (!items.length) return null;

  return (
    <div
      className="pointer-events-none fixed z-[200] flex w-[min(24rem,calc(100vw-1.5rem))] flex-col gap-2"
      style={{ top: 16, left: 16, right: "auto", bottom: "auto" }}
      aria-live="polite"
    >
      {items.map((t) => (
        <div
          key={t.id}
          className={`pointer-events-auto rounded-xl border px-3.5 py-3 shadow-lg shadow-slate-900/10 ${toneStyles[t.tone]}`}
          role="status"
        >
          <div className="flex items-start gap-2.5">
            <ToneIcon tone={t.tone} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold leading-snug">{t.title}</p>
              {t.body ? (
                <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed opacity-90">{t.body}</p>
              ) : null}
            </div>
            <button
              type="button"
              className="rounded-md p-0.5 text-slate-500 hover:bg-black/5 hover:text-slate-800"
              aria-label="Dismiss"
              onClick={() => onDismiss(t.id)}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
