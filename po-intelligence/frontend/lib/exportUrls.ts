/**
 * Download URL builders for PO exports.
 * Self-contained so client UI is not broken by a stale webpack chunk of lib/api.
 */

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

export type ExportSearchParams = {
  format?: "xlsx" | "docx" | "csv";
  customer?: string;
  technology?: string;
  value_min?: string;
  value_max?: string;
  date_from?: string;
  date_to?: string;
  po_number?: string;
  q?: string;
};

function buildQuery(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") continue;
    sp.set(key, String(value));
  }
  const q = sp.toString();
  return q ? `?${q}` : "";
}

export function poExportUrl(poId: string, format: "xlsx" | "docx" | "csv"): string {
  return `${API_BASE}/api/pos/${encodeURIComponent(poId)}/export?format=${format}`;
}

export function searchExportUrl(params: ExportSearchParams = {}): string {
  const query = buildQuery({
    format: params.format ?? "xlsx",
    customer: params.customer,
    technology: params.technology,
    value_min: params.value_min,
    value_max: params.value_max,
    date_from: params.date_from,
    date_to: params.date_to,
    po_number: params.po_number,
    q: params.q,
  });
  return `${API_BASE}/api/pos/export${query}`;
}
