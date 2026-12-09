"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, FolderSync, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SyncToastStack, type SyncToastItem } from "@/components/SyncToast";
import {
  allPosExcelUrl,
  fetchDrivePing,
  fetchJob,
  perPoExcelZipUrl,
  runAgentExtract,
  type AgentExtractResponse,
  type DriveSyncFileResult,
  type DriveSyncResponse,
} from "@/lib/api";

type LiveFile = DriveSyncFileResult & {
  jobStatus?: string;
};

function isSoftFail(error?: string | null): boolean {
  const e = (error || "").toLowerCase();
  return (
    e.includes("cancelled:") ||
    e.includes("skipped:") ||
    e.includes("multi-po catalog") ||
    e.includes("unblocked queue")
  );
}

function summarizeJobs(files: LiveFile[]) {
  const withJobs = files.filter((f) => f.job_id);
  let pending = 0;
  let running = 0;
  let succeeded = 0;
  let failed = 0;
  let skipped = 0;
  for (const f of withJobs) {
    const s = (f.jobStatus || f.status || "").toLowerCase();
    if (s === "succeeded" || s === "ingested" || s === "updated") succeeded += 1;
    else if (s === "failed" && isSoftFail(f.error)) skipped += 1;
    else if (s === "failed") failed += 1;
    else if (s === "running") running += 1;
    else pending += 1;
  }
  return { withJobs: withJobs.length, pending, running, succeeded, failed, skipped };
}

function isTerminal(status: string | undefined): boolean {
  const s = (status || "").toLowerCase();
  return s === "succeeded" || s === "failed" || s === "ingested" || s === "updated";
}

export function DriveSyncPanel() {
  const [url, setUrl] = useState("");
  const [result, setResult] = useState<DriveSyncResponse | AgentExtractResponse | null>(null);
  const [liveFiles, setLiveFiles] = useState<LiveFile[]>([]);
  const [toasts, setToasts] = useState<SyncToastItem[]>([]);
  const [tracking, setTracking] = useState(false);
  const liveFilesRef = useRef<LiveFile[]>([]);
  const progressToastId = useRef("drive-sync-progress");
  const doneNotified = useRef(false);

  const ping = useQuery({
    queryKey: ["drive-ping"],
    queryFn: fetchDrivePing,
    retry: false,
  });

  const pushToast = useCallback((toast: SyncToastItem, replaceId?: string) => {
    setToasts((prev) => {
      const without = replaceId ? prev.filter((t) => t.id !== replaceId) : prev;
      const next = [...without.filter((t) => t.id !== toast.id), toast];
      return next.slice(-4);
    });
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const updateProgressToast = useCallback(
    (files: LiveFile[]) => {
      const summary = summarizeJobs(files);
      const left = summary.pending + summary.running;
      if (left <= 0) return;

      const runningNames = files
        .filter((f) => (f.jobStatus || "").toLowerCase() === "running")
        .map((f) => f.filename)
        .slice(0, 3);
      const waitingNames = files
        .filter((f) => !isTerminal(f.jobStatus) && (f.jobStatus || "").toLowerCase() !== "running")
        .filter((f) => f.job_id)
        .map((f) => f.filename)
        .slice(0, 3);

      const lines = [
        `${left} still updating · ${summary.succeeded} done · ${summary.failed} failed`,
        runningNames.length ? `Running: ${runningNames.join(", ")}` : null,
        !runningNames.length && waitingNames.length
          ? `Waiting: ${waitingNames.join(", ")}`
          : null,
      ]
        .filter(Boolean)
        .join("\n");

      pushToast(
        {
          id: progressToastId.current,
          tone: "progress",
          title: "Extraction in progress",
          body: lines,
          sticky: true,
        },
        progressToastId.current
      );
    },
    [pushToast]
  );

  const finishTracking = useCallback(
    (files: LiveFile[]) => {
      if (doneNotified.current) return;
      doneNotified.current = true;
      const summary = summarizeJobs(files);
      dismissToast(progressToastId.current);
      dismissToast("drive-sync-queued");
      const ok = summary.succeeded + summary.skipped;
      pushToast({
        id: "drive-sync-done",
        tone: summary.failed ? "error" : "success",
        title: summary.failed
          ? "Drive sync finished with some failures"
          : ok
            ? "All Drive POs updated"
            : "Drive sync finished",
        body: [
          summary.succeeded ? `${summary.succeeded} extracted/updated` : null,
          summary.skipped ? `${summary.skipped} skipped (catalog / superseded)` : null,
          summary.failed ? `${summary.failed} failed` : null,
          "Chatbot & Excel use Postgres data — refresh chat if needed.",
        ]
          .filter(Boolean)
          .join(" · "),
      });
      setTracking(false);
    },
    [dismissToast, pushToast]
  );

  const sync = useMutation({
    // Preferred path: 5 agents × 5 PDFs — extract + classify into DB immediately.
    mutationFn: () => runAgentExtract(url.trim()),
    onSuccess: (data) => {
      setResult(data);
      setLiveFiles([]);
      liveFilesRef.current = [];
      setTracking(false);
      doneNotified.current = true;
      pushToast({
        id: "drive-sync-done",
        tone: data.failed ? "error" : "success",
        title: data.failed
          ? "Agent extract finished with errors"
          : "5-agent extract complete",
        body: [
          data.message,
          `${data.succeeded} stored · ${data.failed} failed · ${data.skipped} skipped`,
          "Categories (Servers/Storage/…) written for filter & chat.",
        ]
          .filter(Boolean)
          .join(" · "),
      });
    },
    onError: (err) => {
      pushToast({
        id: "drive-sync-error",
        tone: "error",
        title: "Agent extract failed",
        body: (err as Error).message,
      });
    },
  });

  useEffect(() => {
    setResult(null);
    setLiveFiles([]);
    liveFilesRef.current = [];
    setTracking(false);
    doneNotified.current = false;
  }, [url]);

  useEffect(() => {
    if (!tracking) return;

    let cancelled = false;

    const tick = async () => {
      const current = liveFilesRef.current;
      const pending = current.filter((f) => f.job_id && !isTerminal(f.jobStatus));
      if (!pending.length) {
        finishTracking(current);
        return;
      }

      const updates = await Promise.all(
        pending.map(async (f) => {
          try {
            const job = await fetchJob(f.job_id!);
            return { id: f.job_id!, status: job.status, error: job.error };
          } catch {
            return null;
          }
        })
      );
      if (cancelled) return;

      const next = current.map((f) => {
        const hit = updates.find((u) => u && u.id === f.job_id);
        if (!hit) return f;
        const terminalOk = hit.status === "succeeded";
        return {
          ...f,
          jobStatus: terminalOk
            ? f.status === "updating"
              ? "updated"
              : "succeeded"
            : hit.status,
          error: hit.error ?? f.error,
          status: terminalOk
            ? f.status === "updating"
              ? "updated"
              : "queued"
            : hit.status === "failed"
              ? "failed"
              : f.status,
        };
      });

      liveFilesRef.current = next;
      setLiveFiles(next);

      const still = next.filter((f) => f.job_id && !isTerminal(f.jobStatus));
      if (!still.length) {
        finishTracking(next);
      } else {
        updateProgressToast(next);
      }
    };

    void tick();
    const id = window.setInterval(() => void tick(), 2500);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [tracking, finishTracking, updateProgressToast]);

  const configured = ping.data?.configured ?? false;
  const summary = summarizeJobs(liveFiles);
  const agentResult =
    result && "agent_count" in result ? (result as AgentExtractResponse) : null;
  const driveResult =
    result && "folder_id" in result ? (result as DriveSyncResponse) : null;
  const displayFiles: LiveFile[] = liveFiles.length
    ? liveFiles
    : agentResult
      ? agentResult.results.map((r, i) => ({
          filename: r.filename,
          drive_file_id: `agent-${r.agent_id}-${i}`,
          status: r.status,
          error: r.error,
          message: r.po_number
            ? `PO ${r.po_number} · ${r.line_item_count ?? 0} lines · agent ${r.agent_id}`
            : `agent ${r.agent_id}`,
        }))
      : driveResult?.files ?? [];

  return (
    <>
      <section className="overflow-hidden rounded-2xl border border-sky-100 bg-gradient-to-br from-sky-50 via-white to-teal-50 shadow-sm">
        <div className="border-b border-sky-100/80 bg-sky-700/95 px-5 py-4 text-white">
          <h2 className="text-lg font-semibold tracking-tight">Google Drive folder</h2>
          <p className="mt-1 text-sm text-sky-50">
            Paste a Drive folder link — 5 agents extract PDFs into Postgres (header + line items +
            category: Servers/Storage/…), then Excel and chatbot.
          </p>
        </div>

        <div className="space-y-4 p-5">
          {!ping.isLoading && !configured ? (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950">
              Drive is not configured yet. Set{" "}
              <code className="font-mono text-xs">GOOGLE_DRIVE_API_KEY</code> in backend{" "}
              <code className="font-mono text-xs">.env</code> (folder must be &quot;Anyone with the
              link&quot;), or set <code className="font-mono text-xs">GOOGLE_SERVICE_ACCOUNT_JSON</code>{" "}
              and share the folder with that service account.
            </p>
          ) : null}

          <label className="block space-y-1.5">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Drive folder link
            </span>
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://drive.google.com/drive/folders/...."
              className="w-full rounded-xl border border-sky-200 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none ring-sky-300 placeholder:text-slate-400 focus:ring-2"
            />
          </label>

          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              className="rounded-xl border-sky-800 bg-sky-700 hover:bg-sky-800"
              disabled={!url.trim() || sync.isPending || !configured}
              onClick={() => sync.mutate()}
            >
              {sync.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Syncing Drive...
                </>
              ) : tracking ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Updating POs…
                </>
              ) : (
                <>
                  <FolderSync className="h-4 w-4" />
                  Extract with 5 agents
                </>
              )}
            </Button>
            <a
              href={allPosExcelUrl()}
              download="all_pos_combined.xlsx"
              className="inline-flex h-9 items-center justify-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-4 text-sm font-medium text-emerald-900 hover:bg-emerald-100"
            >
              <Download className="h-4 w-4" />
              Combined Excel
            </a>
            <a
              href={perPoExcelZipUrl(true)}
              download="po_excels_per_po.zip"
              className="inline-flex h-9 items-center justify-center gap-2 rounded-xl border border-indigo-300 bg-indigo-50 px-4 text-sm font-medium text-indigo-900 hover:bg-indigo-100"
            >
              <Download className="h-4 w-4" />
              ZIP (1 Excel per PO)
            </a>
          </div>
          <p className="text-xs text-slate-500">
            Uses <strong>5 agents × 5 PDFs</strong> batches. Stores header, line items, and
            categories (Servers, Storage, Networking, …) for filter/chat. Combined Excel has
            <strong>one row per PO</strong> (customer, year, vendor, codes, amounts with/without
            tax, items merged, contact) with <strong>NA</strong> where a value is missing.
          </p>

          {sync.isError ? (
            <p className="text-sm text-rose-700">{(sync.error as Error).message}</p>
          ) : null}

          {result ? (
            <div className="space-y-3 rounded-xl border border-sky-100 bg-white/90 p-4">
              <p className="text-sm font-medium text-slate-800">{result.message}</p>
              <p className="text-xs text-slate-500">
                {agentResult
                  ? `Agents ${agentResult.agent_count} · batch ${agentResult.batch_size} · stored ${agentResult.succeeded} · failed ${agentResult.failed} · skipped ${agentResult.skipped} · ${agentResult.elapsed_sec}s`
                  : driveResult
                    ? `New ${driveResult.queued} · Updating ${driveResult.updated ?? 0} · Duplicates ${driveResult.duplicates} · Failed ${driveResult.failed} · Skipped ${driveResult.skipped}`
                    : null}
                {tracking || summary.withJobs > 0
                  ? ` · Live: ${summary.succeeded} done, ${summary.running} running, ${summary.pending} waiting, ${summary.failed} failed`
                  : null}
              </p>
              {displayFiles.length ? (
                <ul className="max-h-48 overflow-y-auto text-sm text-slate-700">
                  {displayFiles.map((f) => {
                    const raw = ((f as LiveFile).jobStatus || f.status || "").toLowerCase();
                    const live =
                      raw === "failed" && isSoftFail(f.error)
                        ? "skipped"
                        : (f as LiveFile).jobStatus || f.status;
                    return (
                      <li
                        key={`${f.drive_file_id}-${f.filename}`}
                        className="flex items-start justify-between gap-2 border-t border-slate-100 py-1.5 first:border-0"
                      >
                        <span className="min-w-0 truncate">
                          {f.filename}
                          {f.message ? (
                            <span className="ml-2 text-xs text-slate-400">{f.message}</span>
                          ) : null}
                        </span>
                        <span className="shrink-0 text-xs capitalize text-slate-500">
                          {live}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>
          ) : null}
        </div>
      </section>

      <SyncToastStack items={toasts} onDismiss={dismissToast} />
    </>
  );
}
