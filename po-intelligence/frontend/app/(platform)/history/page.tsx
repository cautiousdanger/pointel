"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { fetchPos } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";

const NA = "N/A";

function cell(value: string | null | undefined): string {
  if (!value) return NA;
  const s = value.trim();
  if (!s || s === "-" || s === "\u2014") return NA;
  return s;
}

export default function HistoryPage() {
  const list = useQuery({
    queryKey: ["history-pos"],
    queryFn: () => fetchPos({ page: 1, page_size: 100 }),
  });

  const rows = list.data?.items ?? [];

  return (
    <div className="space-y-6">
      <section className="overflow-hidden rounded-2xl border border-sky-100 bg-gradient-to-br from-sky-50 via-white to-teal-50 shadow-sm">
        <div className="border-b border-sky-100/80 bg-sky-600/95 px-5 py-4 text-white">
          <h2 className="text-lg font-semibold tracking-tight">History</h2>
          <p className="mt-1 text-sm text-sky-50">
            Past uploaded POs saved in the database. Click a row to open full extracted info.
          </p>
        </div>

        <div className="p-5">
          {list.isLoading ? (
            <p className="text-sm text-slate-500">Loading history...</p>
          ) : list.isError ? (
            <p className="text-sm text-rose-700">{list.error.message}</p>
          ) : rows.length === 0 ? (
            <p className="text-sm text-slate-500">
              No POs yet. Upload one from the{" "}
              <Link href="/" className="font-medium text-teal-700 underline">
                Upload PO
              </Link>{" "}
              tab.
            </p>
          ) : (
            <div className="overflow-hidden rounded-xl border border-sky-100">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-sm">
                  <thead className="bg-sky-50 text-xs uppercase tracking-wide text-sky-900">
                    <tr>
                      <th className="px-4 py-2.5 font-semibold">PO number</th>
                      <th className="px-4 py-2.5 font-semibold">Customer</th>
                      <th className="px-4 py-2.5 font-semibold">Date</th>
                      <th className="px-4 py-2.5 font-semibold">Total</th>
                      <th className="px-4 py-2.5 font-semibold">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((po, idx) => {
                      const total = formatMoney(po.grand_total, po.currency);
                      const totalShow =
                        !total || total === "-" || total === "\u2014" ? NA : total;
                      return (
                        <tr
                          key={po.id}
                          className={idx % 2 === 0 ? "bg-white" : "bg-sky-50/40"}
                        >
                          <td className="px-4 py-3">
                            <Link
                              href={`/history/${po.id}`}
                              className="font-semibold text-teal-700 hover:underline"
                            >
                              {cell(po.po_number)}
                            </Link>
                          </td>
                          <td className="px-4 py-3 text-slate-700">
                            {cell(po.customer_name)}
                          </td>
                          <td className="px-4 py-3 text-slate-700">
                            {cell(formatDate(po.po_date))}
                          </td>
                          <td className="px-4 py-3 text-slate-700">{totalShow}</td>
                          <td className="px-4 py-3">
                            <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-medium capitalize text-emerald-800">
                              {cell(po.extraction_status)}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
