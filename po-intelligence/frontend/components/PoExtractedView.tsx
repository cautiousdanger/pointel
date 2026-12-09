"use client";

import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { PoDetail, PoLineItem } from "@/lib/api";
import { poExportUrl } from "@/lib/exportUrls";
import { formatDate, formatMoney } from "@/lib/format";

function hasValue(value: unknown): boolean {
  if (value === null || value === undefined) return false;
  const s = String(value).trim();
  if (!s) return false;
  if (s === "-" || s === "\u2014" || s === "N/A" || s === "null") return false;
  if (setOnlyStars(s)) return false;
  return true;
}

function setOnlyStars(s: string): boolean {
  return s.length > 0 && [...s].every((ch) => ch === "*");
}

function display(value: unknown): string {
  if (!hasValue(value)) return "";
  return String(value).trim();
}

function displayMoney(amount: unknown, currency?: string | null): string {
  if (!hasValue(amount)) return "";
  if (setOnlyStars(String(amount))) return "";
  const formatted = formatMoney(amount as string | number, currency);
  if (!formatted || formatted === "-" || formatted === "\u2014") return "";
  return formatted;
}

function displayDate(value: unknown): string {
  if (!hasValue(value)) return "";
  const formatted = formatDate(String(value));
  if (!formatted || formatted === "-" || formatted === "\u2014") return "";
  return formatted;
}

function buildHeaderRows(po: PoDetail): { label: string; value: string }[] {
  const candidates: { label: string; value: string }[] = [
    { label: "PO number", value: display(po.po_number) },
    { label: "Customer", value: display(po.customer_name) },
    { label: "Vendor / Partner", value: display(po.vendor_name) },
    { label: "Bidder", value: display(po.bidder_name) },
    { label: "PO date", value: displayDate(po.po_date) },
    { label: "Currency", value: display(po.currency) },
    { label: "Subtotal", value: displayMoney(po.subtotal, po.currency) },
    { label: "Tax total", value: displayMoney(po.tax_total, po.currency) },
    { label: "Grand total", value: displayMoney(po.grand_total, po.currency) },
    {
      label: "Categories",
      value: po.categories?.length ? po.categories.join(", ") : "",
    },
    { label: "Terms", value: display(po.terms_text) },
  ];

  const extras = po.extra_fields ?? {};
  for (const [label, raw] of Object.entries(extras)) {
    const value = display(raw);
    if (!value) continue;
    // Avoid duplicating a standard row already shown
    const already = candidates.some(
      (c) => c.label.toLowerCase() === label.toLowerCase() && c.value
    );
    if (!already) candidates.push({ label, value });
  }

  return candidates.filter((r) => r.value);
}

function lineColumnKeys(items: PoLineItem[]): string[] {
  // Order common columns first when present; any other doc-specific keys follow.
  const preferred = [
    "serial_no",
    "description",
    "Need By / Activity End Date",
    "Need By/ Activity End Date",
    "quantity",
    "UOM",
    "unit_price",
    "line_total",
    "SAC Number",
    "HSN Number",
    "product_details",
    "tax",
    "source_page",
  ];
  const present = new Set<string>();
  for (const li of items) {
    if (hasValue(li.serial_no)) present.add("serial_no");
    if (hasValue(li.description)) present.add("description");
    if (hasValue(li.product_details)) present.add("product_details");
    if (hasValue(li.quantity)) present.add("quantity");
    if (hasValue(li.unit_price)) present.add("unit_price");
    if (hasValue(li.line_total)) present.add("line_total");
    if (hasValue(li.tax)) present.add("tax");
    if (hasValue(li.source_page)) present.add("source_page");
    for (const [k, v] of Object.entries(li.extra_fields ?? {})) {
      if (hasValue(v)) present.add(k);
    }
  }
  const ordered = preferred.filter((k) => present.has(k));
  for (const k of present) {
    if (!ordered.includes(k)) ordered.push(k);
  }
  return ordered;
}

function columnLabel(key: string): string {
  const map: Record<string, string> = {
    serial_no: "#",
    description: "Description",
    product_details: "Product details",
    quantity: "Qty",
    unit_price: "Unit price",
    line_total: "Line total",
    tax: "Tax",
    source_page: "Page",
  };
  return map[key] ?? key;
}

function cellFor(li: PoLineItem, key: string, currency?: string | null): string {
  if (key === "serial_no") return display(li.serial_no);
  if (key === "description") return display(li.description);
  if (key === "product_details") return display(li.product_details);
  if (key === "quantity") return display(li.quantity);
  if (key === "unit_price") return displayMoney(li.unit_price, currency);
  if (key === "line_total") return displayMoney(li.line_total, currency);
  if (key === "tax") return displayMoney(li.tax, currency);
  if (key === "source_page") return display(li.source_page);
  return display(li.extra_fields?.[key]);
}

export function PoExtractedView({ po }: { po: PoDetail }) {
  const headerRows = buildHeaderRows(po);
  const lineItems = po.line_items ?? [];
  const columns = lineColumnKeys(lineItems);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-teal-700">
            Extracted from this document
          </p>
          <p className="mt-1 text-sm text-slate-600">
            Only fields found in this PO are shown (no empty placeholders).
          </p>
        </div>
        <DownloadRow poId={po.id} />
      </div>

      <div className="overflow-hidden rounded-xl border border-teal-100">
        <div className="bg-teal-600 px-4 py-2 text-sm font-semibold text-white">PO header</div>
        {headerRows.length === 0 ? (
          <p className="px-4 py-6 text-sm text-slate-500">No header fields detected in this document.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[480px] text-left text-sm">
              <thead className="bg-teal-50 text-xs uppercase tracking-wide text-teal-800">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Field</th>
                  <th className="px-4 py-2.5 font-semibold">Value</th>
                </tr>
              </thead>
              <tbody>
                {headerRows.map((row, i) => (
                  <tr key={`${row.label}-${i}`} className={i % 2 === 0 ? "bg-white" : "bg-slate-50/80"}>
                    <td className="px-4 py-2.5 font-medium text-slate-600">{row.label}</td>
                    <td className="px-4 py-2.5 font-semibold text-slate-900 whitespace-pre-wrap">
                      {row.value}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-sky-100">
        <div className="bg-sky-600 px-4 py-2 text-sm font-semibold text-white">
          Line items {lineItems.length ? `(${lineItems.length})` : ""}
        </div>
        {lineItems.length === 0 ? (
          <p className="px-4 py-6 text-sm text-slate-500">No line items found in this document.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-sky-50 text-xs uppercase tracking-wide text-sky-900">
                <tr>
                  {columns.map((col) => (
                    <th key={col} className="px-3 py-2.5 font-semibold whitespace-nowrap">
                      {columnLabel(col)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {lineItems.map((li, idx) => (
                  <tr key={li.id ?? idx} className={idx % 2 === 0 ? "bg-white" : "bg-sky-50/40"}>
                    {columns.map((col) => {
                      const value = cellFor(li, col, po.currency);
                      return (
                        <td
                          key={col}
                          className={`px-3 py-2.5 whitespace-pre-wrap ${
                            col === "description" ? "font-medium text-slate-900 min-w-[220px]" : "text-slate-800"
                          }`}
                        >
                          {value || <span className="text-slate-300">-</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function DownloadRow({ poId }: { poId: string }) {
  const formats: { format: "xlsx" | "docx" | "csv"; label: string; className: string }[] = [
    {
      format: "xlsx",
      label: "Excel",
      className: "border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100",
    },
    {
      format: "docx",
      label: "Word",
      className: "border-indigo-300 bg-indigo-50 text-indigo-900 hover:bg-indigo-100",
    },
    {
      format: "csv",
      label: "CSV",
      className: "border-orange-300 bg-orange-50 text-orange-900 hover:bg-orange-100",
    },
  ];

  return (
    <div className="flex flex-wrap gap-2">
      {formats.map((f) => (
        <a key={f.format} href={poExportUrl(poId, f.format)} download>
          <Button type="button" variant="secondary" className={`gap-1.5 rounded-lg ${f.className}`}>
            <Download className="h-3.5 w-3.5" />
            {f.label}
          </Button>
        </a>
      ))}
    </div>
  );
}
