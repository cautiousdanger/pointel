"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { PoExtractedView } from "@/components/PoExtractedView";
import { fetchPoById } from "@/lib/api";

export default function HistoryDetailPage() {
  const params = useParams();
  const id = String(params.id ?? "");

  const po = useQuery({
    queryKey: ["history-po", id],
    queryFn: () => fetchPoById(id),
    enabled: Boolean(id),
  });

  return (
    <div className="space-y-6">
      <Link
        href="/history"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-teal-700 hover:underline"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to History
      </Link>

      <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 bg-gradient-to-r from-slate-50 to-sky-50 px-5 py-4">
          {po.isLoading ? (
            <p className="text-sm text-slate-500">Loading PO...</p>
          ) : po.isError ? (
            <p className="text-sm text-rose-700">{po.error.message}</p>
          ) : po.data ? (
            <>
              <h2 className="text-lg font-semibold text-slate-900">
                {po.data.po_number || "PO detail"}
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Saved extraction from the database
              </p>
            </>
          ) : null}
        </div>

        {po.data ? (
          <div className="p-5">
            <PoExtractedView po={po.data} />
          </div>
        ) : null}
      </article>
    </div>
  );
}
