"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchReviewQueue,
  patchReviewItem,
  type ReviewPatch,
  type ReviewQueueItem,
} from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { Button } from "@/components/ui/button";

const NA = "N/A";

function cell(value: string | null | undefined): string {
  if (!value) return NA;
  const s = value.trim();
  if (!s || s === "-" || s === "\u2014") return NA;
  return s;
}

export default function ReviewPage() {
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [poNumber, setPoNumber] = useState("");
  const [customerName, setCustomerName] = useState("");
  const [poDate, setPoDate] = useState("");
  const [currency, setCurrency] = useState("");
  const [grandTotal, setGrandTotal] = useState("");
  const [error, setError] = useState<string | null>(null);

  const queue = useQuery({
    queryKey: ["review-queue"],
    queryFn: fetchReviewQueue,
  });

  const pending = useMemo(
    () =>
      (queue.data ?? []).filter(
        (r) => r.status === "pending" || r.status === "needs_review" || !r.status
      ),
    [queue.data]
  );

  const selected: ReviewQueueItem | undefined = useMemo(() => {
    const all = queue.data ?? [];
    if (selectedId) return all.find((r) => r.id === selectedId);
    return pending[0] ?? all[0];
  }, [queue.data, pending, selectedId]);

  const activeId = selected?.id ?? null;

  function loadForm(item: ReviewQueueItem | undefined) {
    const po = item?.purchase_order;
    setPoNumber(po?.po_number ?? "");
    setCustomerName(po?.customer_name ?? "");
    setPoDate(po?.po_date ? String(po.po_date).slice(0, 10) : "");
    setCurrency(po?.currency ?? "INR");
    setGrandTotal(
      po?.grand_total != null && po.grand_total !== ""
        ? String(po.grand_total)
        : ""
    );
    setError(null);
  }

  useEffect(() => {
    loadForm(selected);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  const saveMut = useMutation({
    mutationFn: async (opts: { approve: boolean }) => {
      if (!activeId) throw new Error("No review item selected");
      const body: ReviewPatch = {
        po_number: poNumber || undefined,
        customer_name: customerName || undefined,
        currency: currency || undefined,
        approve: opts.approve || undefined,
        status: opts.approve ? "approved" : undefined,
      };
      if (poDate) body.po_date = poDate;
      if (grandTotal.trim()) {
        const n = Number(String(grandTotal).replace(/,/g, ""));
        if (!Number.isNaN(n)) body.grand_total = n;
      }
      return patchReviewItem(activeId, body);
    },
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["review-queue"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  return (
    <div className="space-y-6">
      <section className="overflow-hidden rounded-2xl border border-amber-100 bg-gradient-to-br from-amber-50 via-white to-orange-50 shadow-sm">
        <div className="border-b border-amber-100/80 bg-amber-600/95 px-5 py-4 text-white">
          <h2 className="text-lg font-semibold tracking-tight">Review queue</h2>
          <p className="mt-1 text-sm text-amber-50">
            Fix missing PO fields (date, total, customer) then approve. Excel regenerates on save.
          </p>
        </div>

        <div className="grid gap-5 p-5 lg:grid-cols-[1.1fr_1fr]">
          <div className="overflow-hidden rounded-xl border border-amber-100">
            <div className="border-b border-amber-100 bg-amber-50 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-amber-900">
              Pending ({pending.length})
            </div>
            {queue.isLoading ? (
              <p className="p-4 text-sm text-slate-500">Loading review queue…</p>
            ) : queue.isError ? (
              <p className="p-4 text-sm text-rose-700">{queue.error.message}</p>
            ) : pending.length === 0 ? (
              <p className="p-4 text-sm text-slate-500">
                No items need review.{" "}
                <Link href="/history" className="font-medium text-teal-700 underline">
                  View history
                </Link>
              </p>
            ) : (
              <ul className="max-h-[28rem] divide-y divide-amber-50 overflow-y-auto">
                {pending.map((item) => {
                  const po = item.purchase_order;
                  const active = item.id === activeId;
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        className={`w-full px-4 py-3 text-left text-sm transition ${
                          active ? "bg-amber-100/70" : "bg-white hover:bg-amber-50/60"
                        }`}
                        onClick={() => {
                          setSelectedId(item.id);
                          loadForm(item);
                        }}
                      >
                        <div className="font-semibold text-slate-900">
                          {cell(po?.po_number)}
                        </div>
                        <div className="mt-0.5 text-xs text-slate-600">
                          {cell(po?.customer_name)} ·{" "}
                          {formatMoney(po?.grand_total, po?.currency) || NA}
                        </div>
                        <div className="mt-1 text-xs text-amber-800">{item.reason || "needs_review"}</div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <div className="rounded-xl border border-amber-100 bg-white p-4">
            {!selected ? (
              <p className="text-sm text-slate-500">Select a queue item to edit.</p>
            ) : (
              <div className="space-y-3">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Edit fields</h3>
                  <p className="text-xs text-slate-500">
                    Status: {selected.status} ·{" "}
                    {selected.purchase_order?.id ? (
                      <Link
                        href={`/history/${selected.purchase_order.id}`}
                        className="text-teal-700 underline"
                      >
                        Open PO
                      </Link>
                    ) : null}
                  </p>
                </div>

                <label className="block text-xs font-medium text-slate-600">
                  PO number
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    value={poNumber}
                    onChange={(e) => setPoNumber(e.target.value)}
                  />
                </label>
                <label className="block text-xs font-medium text-slate-600">
                  Customer
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    value={customerName}
                    onChange={(e) => setCustomerName(e.target.value)}
                  />
                </label>
                <label className="block text-xs font-medium text-slate-600">
                  PO date
                  <input
                    type="date"
                    className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    value={poDate}
                    onChange={(e) => setPoDate(e.target.value)}
                  />
                </label>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block text-xs font-medium text-slate-600">
                    Currency
                    <input
                      className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                      value={currency}
                      onChange={(e) => setCurrency(e.target.value)}
                    />
                  </label>
                  <label className="block text-xs font-medium text-slate-600">
                    Grand total
                    <input
                      className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                      value={grandTotal}
                      onChange={(e) => setGrandTotal(e.target.value)}
                      placeholder="e.g. 11539200"
                    />
                  </label>
                </div>

                {selected.purchase_order?.po_date || selected.purchase_order?.grand_total ? (
                  <p className="text-xs text-slate-500">
                    Stored: date={formatDate(selected.purchase_order?.po_date) || NA}, total=
                    {formatMoney(
                      selected.purchase_order?.grand_total,
                      selected.purchase_order?.currency
                    ) || NA}
                  </p>
                ) : null}

                {error ? <p className="text-sm text-rose-700">{error}</p> : null}

                <div className="flex flex-wrap gap-2 pt-1">
                  <Button
                    type="button"
                    disabled={saveMut.isPending || !activeId}
                    onClick={() => saveMut.mutate({ approve: false })}
                    className="bg-slate-800 text-white hover:bg-slate-900"
                  >
                    Save edits
                  </Button>
                  <Button
                    type="button"
                    disabled={saveMut.isPending || !activeId}
                    onClick={() => saveMut.mutate({ approve: true })}
                    className="bg-teal-700 text-white hover:bg-teal-800"
                  >
                    Approve
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
