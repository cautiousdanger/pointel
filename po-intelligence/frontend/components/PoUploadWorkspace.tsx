"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { FileUp, Loader2 } from "lucide-react";
import { DriveSyncPanel } from "@/components/DriveSyncPanel";
import { PoExtractedView } from "@/components/PoExtractedView";
import { Button } from "@/components/ui/button";
import {
  fetchJob,
  fetchPoByDocument,
  fetchPoById,
  uploadDocuments,
  type JobRecord,
  type PoDetail,
  type UploadResult,
} from "@/lib/api";

type TrackedUpload = UploadResult & {
  trackId: string;
  job?: JobRecord | null;
  po?: PoDetail | null;
};

function statusTone(status: string): string {
  if (status === "succeeded" || status === "ingested" || status === "duplicate") {
    return "bg-emerald-100 text-emerald-800 border-emerald-200";
  }
  if (status === "failed") return "bg-rose-100 text-rose-800 border-rose-200";
  if (status === "queued" || status === "running" || status === "pending") {
    return "bg-amber-100 text-amber-900 border-amber-200";
  }
  return "bg-slate-100 text-slate-700 border-slate-200";
}

export default function PoUploadWorkspace() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selected, setSelected] = useState<File[]>([]);
  const [tracked, setTracked] = useState<TrackedUpload[]>([]);

  const upload = useMutation({
    mutationFn: () => uploadDocuments(selected),
    onSuccess: async (result) => {
      const enriched = await Promise.all(
        result.map(async (r, index) => {
          let po: PoDetail | null = null;
          if (r.document_id && (!r.job_id || r.status === "duplicate")) {
            try {
              po = await fetchPoByDocument(r.document_id);
            } catch {
              po = null;
            }
          }
          return {
            ...r,
            trackId: r.job_id || r.document_id || `${r.filename}-${Date.now()}-${index}`,
            job: null as JobRecord | null,
            po,
          };
        })
      );
      setTracked(enriched);
      setSelected([]);
      if (inputRef.current) inputRef.current.value = "";
    },
  });

  useEffect(() => {
    const pendingIds = tracked
      .filter((t) => !t.po && t.job_id && t.status !== "failed" && t.status !== "duplicate")
      .map((t) => t.job_id);
    if (!pendingIds.length) return;

    let cancelled = false;
    const tick = async () => {
      const updates = await Promise.all(
        pendingIds.map(async (jobId) => {
          try {
            const job = await fetchJob(jobId);
            let po: PoDetail | null = null;
            if (job.status === "succeeded" && job.result?.po_id) {
              po = await fetchPoById(job.result.po_id);
            } else if (job.status === "succeeded" && job.result?.document_id) {
              po = await fetchPoByDocument(job.result.document_id);
            }
            return { jobId, job, po };
          } catch {
            return null;
          }
        })
      );
      if (cancelled) return;
      setTracked((prev) =>
        prev.map((item) => {
          const hit = updates.find((u) => u && u.jobId === item.job_id);
          if (!hit) return item;
          return {
            ...item,
            status: hit.job.status,
            job: hit.job,
            po: hit.po ?? item.po,
            document_id: hit.job.result?.document_id ?? item.document_id,
          };
        })
      );
    };

    void tick();
    const id = window.setInterval(() => void tick(), 3000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tracked.map((t) => `${t.job_id}:${t.status}:${t.po?.id ?? ""}`).join("|")]);

  return (
    <div className="space-y-8">
      <DriveSyncPanel />

      <section className="overflow-hidden rounded-2xl border border-teal-100 bg-gradient-to-br from-teal-50 via-white to-sky-50 shadow-sm">
        <div className="border-b border-teal-100/80 bg-teal-600/95 px-5 py-4 text-white">
          <h2 className="text-lg font-semibold tracking-tight">Upload PO</h2>
          <p className="mt-1 text-sm text-teal-50">
            PDF, Word, or image - extract fields - table below - download Excel / Word / CSV
          </p>
        </div>

        <div className="space-y-4 p-5">
          <label className="flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-teal-200 bg-white/80 px-4 py-10 transition hover:border-teal-400 hover:bg-teal-50/40">
            <FileUp className="h-8 w-8 text-teal-600" aria-hidden />
            <span className="text-sm font-medium text-slate-800">
              {selected.length
                ? `${selected.length} file${selected.length === 1 ? "" : "s"} selected`
                : "Choose PO file(s)"}
            </span>
            <span className="text-xs text-slate-500">.pdf / .docx / .png / .jpg / .tif / .webp</span>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.docx,.png,.jpg,.jpeg,.tif,.tiff,.webp,application/pdf,image/*"
              multiple
              className="sr-only"
              onChange={(e) => setSelected(Array.from(e.target.files ?? []))}
            />
          </label>

          {selected.length > 0 ? (
            <ul className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
              {selected.map((f) => (
                <li key={`${f.name}-${f.size}`} className="truncate py-0.5">
                  {f.name}
                </li>
              ))}
            </ul>
          ) : null}

          {upload.isError ? (
            <p className="text-sm text-rose-700">{upload.error.message}</p>
          ) : null}

          <Button
            type="button"
            className="w-full rounded-xl border-teal-700 bg-teal-700 hover:bg-teal-800 sm:w-auto"
            disabled={!selected.length || upload.isPending}
            onClick={() => upload.mutate()}
          >
            {upload.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Uploading...
              </>
            ) : (
              "Upload & extract"
            )}
          </Button>
        </div>
      </section>

      {tracked.length ? (
        <section className="space-y-6">
          {tracked.map((item) => (
            <ResultPanel key={item.trackId} item={item} />
          ))}
        </section>
      ) : null}
    </div>
  );
}

function ResultPanel({ item }: { item: TrackedUpload }) {
  const po = item.po;
  const busy = !po && item.status !== "failed" && item.status !== "duplicate";

  return (
    <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-sky-50 px-5 py-3">
        <div className="min-w-0">
          <h3 className="truncate font-semibold text-slate-900">{item.filename}</h3>
          {item.message ? <p className="mt-0.5 text-xs text-slate-500">{item.message}</p> : null}
          {item.job?.error ? <p className="mt-0.5 text-xs text-rose-700">{item.job.error}</p> : null}
        </div>
        <span
          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${statusTone(item.status)}`}
        >
          {item.status}
        </span>
      </div>

      {busy ? (
        <div className="flex items-center gap-3 px-5 py-8 text-sm text-amber-900">
          <Loader2 className="h-5 w-5 animate-spin text-amber-600" />
          Extracting... OCR + AI can take 1-3 minutes. This updates automatically.
        </div>
      ) : null}

      {!po && item.status === "failed" ? (
        <p className="px-5 py-6 text-sm text-rose-700">Extraction failed. Try uploading again.</p>
      ) : null}

      {po ? (
        <div className="p-5">
          <PoExtractedView po={po} />
        </div>
      ) : null}
    </article>
  );
}
