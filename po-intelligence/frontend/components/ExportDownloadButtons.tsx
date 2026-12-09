"use client";

import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { poExportUrl, searchExportUrl, type ExportSearchParams } from "@/lib/exportUrls";

type Props = {
  poId?: string;
  searchParams?: ExportSearchParams;
  className?: string;
  label?: string;
};

const FORMATS: { format: "xlsx" | "docx" | "csv"; label: string }[] = [
  { format: "xlsx", label: "Excel" },
  { format: "docx", label: "Word" },
  { format: "csv", label: "CSV" },
];

export function ExportDownloadButtons({ poId, searchParams, className, label }: Props) {
  return (
    <div className={className}>
      {label ? <p className="mb-2 text-xs uppercase tracking-wide text-[var(--muted)]">{label}</p> : null}
      <div className="flex flex-wrap gap-2">
        {FORMATS.map((f) => {
          const href = poId
            ? poExportUrl(poId, f.format)
            : searchExportUrl({ ...searchParams, format: f.format });
          return (
            <a key={f.format} href={href} download>
              <Button type="button" variant="secondary" className="gap-1.5">
                <Download className="h-3.5 w-3.5" />
                {f.label}
              </Button>
            </a>
          );
        })}
      </div>
    </div>
  );
}
