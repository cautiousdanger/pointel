"use client";

import Link from "next/link";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { PoListItem } from "@/lib/api";
import { formatDate, formatMoney, formatPercent, statusLabel } from "@/lib/format";
import { cn } from "@/lib/utils";

type PoTableProps = {
  rows: PoListItem[];
  loading?: boolean;
  showPdfLink?: boolean;
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
};

function statusVariant(status?: string): "default" | "warning" | "success" | "muted" | "danger" {
  if (!status) return "muted";
  if (status === "approved" || status === "complete") return "success";
  if (status === "needs_review" || status === "pending") return "warning";
  if (status === "failed" || status === "rejected") return "danger";
  return "default";
}

export function PoTable({
  rows,
  loading,
  showPdfLink,
  page,
  pageSize,
  total,
  onPageChange,
}: PoTableProps) {
  const columns: ColumnDef<PoListItem>[] = [
    {
      header: "PO #",
      accessorKey: "po_number",
      cell: ({ row }) => (
        <Link
          href={`/pos/${row.original.id}`}
          className="font-medium text-brand-700 hover:underline"
        >
          {row.original.po_number || "—"}
        </Link>
      ),
    },
    {
      header: "Customer",
      accessorKey: "customer_name",
      cell: ({ getValue }) => getValue() || "—",
    },
    {
      header: "Date",
      accessorKey: "po_date",
      cell: ({ getValue }) => formatDate(getValue() as string),
    },
    {
      header: "Value",
      id: "value",
      cell: ({ row }) => formatMoney(row.original.grand_total, row.original.currency),
    },
    {
      header: "Status",
      accessorKey: "extraction_status",
      cell: ({ row }) => (
        <Badge variant={statusVariant(row.original.extraction_status)}>
          {statusLabel(row.original.extraction_status)}
        </Badge>
      ),
    },
    {
      header: "Confidence",
      accessorKey: "confidence",
      cell: ({ getValue }) => formatPercent(getValue() as string | number | null),
    },
    {
      header: "Categories",
      accessorKey: "categories",
      cell: ({ row }) => {
        const cats = row.original.categories;
        if (!cats?.length) return "—";
        return (
          <span className="text-xs text-[var(--muted)]">{cats.slice(0, 3).join(", ")}</span>
        );
      },
    },
  ];

  if (showPdfLink) {
    columns.push({
      header: "PDF",
      id: "pdf",
      cell: ({ row }) =>
        row.original.document_id ? (
          <a
            href={`/pos/${row.original.id}`}
            className="text-xs text-brand-700 hover:underline"
          >
            View
          </a>
        ) : (
          "—"
        ),
    });
  }

  const table = useReactTable({
    data: rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    pageCount: Math.max(1, Math.ceil(total / pageSize)),
  });

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);

  return (
    <div className="border border-[var(--line)] bg-white/80 backdrop-blur">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="border-b border-[var(--line)] bg-brand-50/50 text-xs uppercase tracking-wide text-[var(--muted)]">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((header) => (
                  <th key={header.id} className="px-3 py-2 font-medium">
                    {flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={columns.length} className="px-3 py-8 text-center text-[var(--muted)]">
                  Loading purchase orders…
                </td>
              </tr>
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-3 py-8 text-center text-[var(--muted)]">
                  No purchase orders match your filters.
                </td>
              </tr>
            ) : (
              table.getRowModel().rows.map((row) => (
                <tr
                  key={row.id}
                  className={cn("border-b border-[var(--line)] last:border-0 hover:bg-brand-50/40")}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-3 py-2.5 align-top">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <div className="flex flex-col gap-2 border-t border-[var(--line)] px-3 py-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs text-[var(--muted)]">
          {total === 0 ? "0 results" : `Showing ${from}–${to} of ${total}`}
        </p>
        <div className="flex gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={page <= 1 || loading}
            onClick={() => onPageChange(page - 1)}
          >
            Previous
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={page >= totalPages || loading}
            onClick={() => onPageChange(page + 1)}
          >
            Next
          </Button>
        </div>
      </div>
    </div>
  );
}