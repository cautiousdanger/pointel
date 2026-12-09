"use client";

import { documentDownloadUrl } from "@/lib/api";
import { cn } from "@/lib/utils";

type PdfPanelProps = {
  documentId?: string | null;
  sourcePage?: number | null;
  title?: string;
  className?: string;
};

export function PdfPanel({ documentId, sourcePage, title = "Source PDF", className }: PdfPanelProps) {
  if (!documentId) {
    return (
      <div
        className={cn(
          "flex min-h-[320px] items-center justify-center border border-[var(--line)] bg-white/60 p-6 text-sm text-[var(--muted)]",
          className
        )}
      >
        No document linked to this record.
      </div>
    );
  }

  const url = documentDownloadUrl(documentId, sourcePage ?? undefined);

  return (
    <section
      className={cn("border border-[var(--line)] bg-white/80", className)}
      aria-label={title}
    >
      <PdfPanelHeader title={title} url={url} sourcePage={sourcePage} />
      <div className="relative h-[min(70vh,640px)] w-full bg-[#e8edf0]">
        <object data={url} type="application/pdf" className="h-full w-full" aria-label={title}>
          <iframe src={url} title={title} className="h-full w-full border-0" />
        </object>
      </div>
    </section>
  );
}

function PdfPanelHeader({
  title,
  url,
  sourcePage,
}: {
  title: string;
  url: string;
  sourcePage?: number | null;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] px-3 py-2">
      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-[var(--muted)]">{title}</p>
        {sourcePage != null ? (
          <p className="text-xs text-brand-700">Extraction references page {sourcePage}</p>
        ) : null}
      </div>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="text-xs font-medium text-brand-700 hover:underline"
      >
        Open in new tab
      </a>
    </div>
  );
}