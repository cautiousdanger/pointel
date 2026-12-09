/**
 * Typed fetch helpers for the FastAPI backend.
 */

// Empty = same origin (Next.js rewrites /api → backend). Works for localhost and LAN IP hosting.
const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

export type HealthResponse = {
  status: string;
  version: string;
  env: string;
};

export type ReadyResponse = {
  status: string;
  database: string;
  version: string;
};

export type Category = {
  id: string;
  name: string;
  keywords: string[] | null;
  active: boolean;
};

export type CategoryInput = {
  name: string;
  keywords?: string[] | null;
  active?: boolean;
};

export type User = {
  id: string;
  email: string;
  name: string;
  role: string;
};

export type PoListItem = {
  id: string;
  po_number: string;
  customer_name?: string;
  po_date?: string | null;
  currency?: string | null;
  grand_total?: number | string | null;
  extraction_status?: string;
  confidence?: number | string | null;
  categories?: string[];
  document_id?: string | null;
};

export type PoLineItem = {
  id?: string;
  serial_no?: number | null;
  description?: string | null;
  product_details?: string | null;
  quantity?: number | string | null;
  unit_price?: number | string | null;
  line_total?: number | string | null;
  tax?: number | string | null;
  source_page?: number | null;
  confidence?: number | string | null;
  /** Document-specific columns (Need By date, UOM, HSN, SAC, ...) */
  extra_fields?: Record<string, unknown> | null;
};

export type PoDetail = PoListItem & {
  line_items?: PoLineItem[];
  terms_text?: string | null;
  document_id?: string | null;
  bidder_name?: string | null;
  vendor_name?: string | null;
  subtotal?: number | string | null;
  tax_total?: number | string | null;
  source_page?: number | null;
  /** Document-specific header labels from this PO only */
  extra_fields?: Record<string, unknown> | null;
};

export type PoListParams = {
  page?: number;
  page_size?: number;
  customer?: string;
  technology?: string;
  value_min?: string;
  value_max?: string;
  date_from?: string;
  date_to?: string;
  po_number?: string;
  q?: string;
};

export type PaginatedPos = {
  items: PoListItem[];
  total: number;
  page: number;
  page_size: number;
};

export type DocumentRecord = {
  id: string;
  filename: string;
  status: string;
  page_count?: number | null;
  sha256?: string;
  ingested_at?: string;
  job_id?: string | null;
};

export type UploadResult = {
  document_id?: string | null;
  job_id: string;
  filename: string;
  status: string;
  message?: string;
};

export type JobRecord = {
  id: string;
  job_type: string;
  status: string;
  payload?: Record<string, unknown> | null;
  result?: { po_id?: string | null; document_id?: string | null; skipped_duplicate?: boolean } | null;
  error?: string | null;
  attempts?: number;
};

export type ReviewQueueItem = {
  id: string;
  po_id: string;
  reason: string;
  status: string;
  assigned_to?: string | null;
  purchase_order?: PoDetail | PoListItem;
};

export type ReviewPatch = {
  status?: string;
  po_number?: string;
  customer_name?: string;
  po_date?: string;
  currency?: string;
  grand_total?: number | string;
  bidder_name?: string;
  vendor_name?: string;
  approve?: boolean;
};

export type DashboardStats = {
  po_count: number;
  needs_review_count: number;
  document_count: number;
  category_count: number;
  api_status?: string;
  database_status?: string;
};

export type ChatResponse = {
  answer: string;
  rows: PoListItem[];
  filter?: Record<string, unknown>;
  currency_note?: string;
  session_id?: string | null;
};

export type ChatSessionSummary = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  size_bytes: number;
  size_label: string;
};

export type ChatHistoryMessage = {
  id: string;
  role: string;
  content: string;
  size_bytes: number;
  size_label: string;
  created_at: string;
};

export type ChatSessionDetail = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  size_bytes: number;
  size_label: string;
  messages: ChatHistoryMessage[];
};

export type RfpRequirementResult = {
  requirement: string;
  result: string;
  evidence_pos?: string[] | string;
  evidence_po?: string[] | string;
  reason?: string;
};

export type RfpMatchResponse = {
  requirements: RfpRequirementResult[];
  disclaimer: string;
  currency_note?: string;
  export_id?: string;
};

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") sp.set(key, String(value));
  }
  const q = sp.toString();
  return q ? `?${q}` : "";
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = String(body.detail);
    } catch {
      /* ignore */
    }
    throw new ApiError(`API failed: ${detail}`, res.status);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: "application/json" },
    cache: "no-store",
  });
  return parseJson<T>(res);
}

async function mutateJson<T>(
  path: string,
  method: string,
  body?: unknown,
  init?: { signal?: AbortSignal }
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal: init?.signal,
  });
  return parseJson<T>(res);
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

function pickString(raw: Record<string, unknown>, ...keys: string[]): string | undefined {
  for (const key of keys) {
    const v = raw[key];
    if (typeof v === "string" && v) return v;
  }
  return undefined;
}

function normalizePoListItem(raw: unknown): PoListItem {
  const r = asRecord(raw);
  const customer = asRecord(r.customer);
  const categoriesRaw = r.categories ?? r.technology_categories;
  let categories: string[] | undefined;
  if (Array.isArray(categoriesRaw)) {
    categories = categoriesRaw.map((c) =>
      typeof c === "string" ? c : String(asRecord(c).name ?? c)
    );
  }
  return {
    id: String(r.id ?? ""),
    po_number: String(r.po_number ?? ""),
    customer_name:
      pickString(r, "customer_name") ?? pickString(customer, "name") ?? undefined,
    po_date: (r.po_date as string | null | undefined) ?? null,
    currency: (r.currency as string | null | undefined) ?? null,
    grand_total: (r.grand_total as number | string | null | undefined) ?? null,
    extraction_status: (r.extraction_status as string | undefined) ?? undefined,
    confidence: (r.confidence as number | string | null | undefined) ?? null,
    categories,
    document_id: (r.document_id as string | null | undefined) ?? null,
  };
}

function normalizePoDetail(raw: unknown): PoDetail {
  const base = normalizePoListItem(raw);
  const r = asRecord(raw);
  const vendor = asRecord(r.vendor);
  const lineItems = Array.isArray(r.line_items)
    ? (r.line_items as PoLineItem[])
    : undefined;
  const extras =
    r.extra_fields && typeof r.extra_fields === "object" && !Array.isArray(r.extra_fields)
      ? (r.extra_fields as Record<string, unknown>)
      : {};
  const normalizedLines = Array.isArray(lineItems)
    ? lineItems.map((li) => {
        const row = asRecord(li);
        const liExtras =
          row.extra_fields && typeof row.extra_fields === "object" && !Array.isArray(row.extra_fields)
            ? (row.extra_fields as Record<string, unknown>)
            : {};
        return { ...(li as PoLineItem), extra_fields: liExtras };
      })
    : undefined;
  return {
    ...base,
    line_items: normalizedLines,
    terms_text: (r.terms_text as string | null | undefined) ?? null,
    bidder_name: (r.bidder_name as string | null | undefined) ?? null,
    vendor_name:
      pickString(r, "vendor_name") ?? pickString(vendor, "name") ?? null,
    subtotal: (r.subtotal as number | string | null | undefined) ?? null,
    tax_total: (r.tax_total as number | string | null | undefined) ?? null,
    source_page: (r.source_page as number | null | undefined) ?? null,
    extra_fields: extras,
  };
}

function normalizePaginatedPos(data: unknown): PaginatedPos {
  if (Array.isArray(data)) {
    const items = data.map(normalizePoListItem);
    return { items, total: items.length, page: 1, page_size: items.length || 20 };
  }
  const r = asRecord(data);
  const itemsRaw = r.items ?? r.results ?? r.data ?? [];
  const items = Array.isArray(itemsRaw) ? itemsRaw.map(normalizePoListItem) : [];
  return {
    items,
    total: Number(r.total ?? items.length),
    page: Number(r.page ?? 1),
    page_size: Number(r.page_size ?? r.limit ?? 20),
  };
}

export function fetchHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>("/health");
}

export function fetchReady(): Promise<ReadyResponse> {
  return getJson<ReadyResponse>("/ready");
}

export function fetchMe(): Promise<User> {
  return getJson<User>("/me");
}

export function fetchCategories(): Promise<Category[]> {
  return getJson<Category[]>("/api/categories");
}

export function createCategory(input: CategoryInput): Promise<Category> {
  return mutateJson<Category>("/api/categories", "POST", input);
}

export function updateCategory(id: string, input: Partial<CategoryInput>): Promise<Category> {
  return mutateJson<Category>(`/api/categories/${encodeURIComponent(id)}`, "PATCH", input);
}

export function deleteCategory(id: string): Promise<void> {
  return mutateJson<void>(`/api/categories/${encodeURIComponent(id)}`, "DELETE");
}

export async function fetchPos(params: PoListParams = {}): Promise<PaginatedPos> {
  const query = buildQuery({
    page: params.page,
    page_size: params.page_size,
    customer: params.customer,
    technology: params.technology,
    value_min: params.value_min,
    value_max: params.value_max,
    date_from: params.date_from,
    date_to: params.date_to,
    po_number: params.po_number,
    q: params.q,
  });
  const data = await getJson<unknown>(`/api/pos${query}`);
  return normalizePaginatedPos(data);
}

export async function fetchPoById(id: string): Promise<PoDetail> {
  const data = await getJson<unknown>(`/api/pos/${encodeURIComponent(id)}`);
  return normalizePoDetail(data);
}

export async function fetchDocuments(): Promise<DocumentRecord[]> {
  try {
    const data = await getJson<unknown>("/api/documents");
    if (Array.isArray(data)) return data as DocumentRecord[];
    const r = asRecord(data);
    const items = r.items ?? r.documents;
    return Array.isArray(items) ? (items as DocumentRecord[]) : [];
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return [];
    throw e;
  }
}

export async function uploadDocuments(files: File[]): Promise<UploadResult[]> {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const res = await fetch(`${API_BASE}/api/documents`, {
    method: "POST",
    body: form,
    cache: "no-store",
  });
  const data = await parseJson<unknown>(res);
  const list = Array.isArray(data) ? data : [data];
  return list.map((item) => {
    const r = asRecord(item);
    return {
      document_id: (r.document_id as string | null | undefined) ?? null,
      job_id: String(r.job_id ?? ""),
      filename: String(r.filename ?? ""),
      status: String(r.status ?? "queued"),
      message: r.message as string | undefined,
    };
  });
}

export function documentDownloadUrl(documentId: string, page?: number): string {
  const pageQ = page != null ? `?page=${page}` : "";
  return `${API_BASE}/api/documents/${encodeURIComponent(documentId)}/download${pageQ}`;
}

export function poExportUrl(poId: string, format: "xlsx" | "docx" | "csv"): string {
  return `${API_BASE}/api/pos/${encodeURIComponent(poId)}/export?format=${format}`;
}

export function searchExportUrl(
  params: PoListParams & { format?: "xlsx" | "docx" | "csv" } = {}
): string {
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

export function fetchJob(jobId: string): Promise<JobRecord> {
  return getJson<JobRecord>(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export async function fetchPoByDocument(documentId: string): Promise<PoDetail> {
  const data = await getJson<unknown>(
    `/api/pos/by-document/${encodeURIComponent(documentId)}`
  );
  return normalizePoDetail(data);
}

export async function fetchReviewQueue(): Promise<ReviewQueueItem[]> {
  try {
    const data = await getJson<unknown>("/api/review");
    const list = Array.isArray(data) ? data : (asRecord(data).items as unknown[]);
    if (!Array.isArray(list)) return [];
    return list.map((item) => {
      const r = asRecord(item);
      const po = r.purchase_order ?? r.po;
      return {
        id: String(r.id),
        po_id: String(r.po_id),
        reason: String(r.reason ?? ""),
        status: String(r.status ?? "pending"),
        assigned_to: (r.assigned_to as string | null | undefined) ?? null,
        purchase_order: po ? normalizePoDetail(po) : undefined,
      };
    });
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 501)) return [];
    throw e;
  }
}

export function patchReviewItem(id: string, body: ReviewPatch): Promise<ReviewQueueItem> {
  return mutateJson<ReviewQueueItem>(`/api/review/${encodeURIComponent(id)}`, "PATCH", body);
}

export async function fetchDashboardStats(): Promise<DashboardStats> {
  try {
    return await getJson<DashboardStats>("/api/dashboard/stats");
  } catch {
    const [readySettled, categoriesSettled, posSettled, reviewSettled, docsSettled] =
      await Promise.allSettled([
        fetchReady(),
        fetchCategories(),
        fetchPos({ page: 1, page_size: 1 }),
        fetchReviewQueue(),
        fetchDocuments(),
      ]);

    const ready = readySettled.status === "fulfilled" ? readySettled.value : undefined;
    const categories =
      categoriesSettled.status === "fulfilled" ? categoriesSettled.value : [];
    const pos = posSettled.status === "fulfilled" ? posSettled.value : { total: 0 };
    const review =
      reviewSettled.status === "fulfilled" ? reviewSettled.value : [];
    const docs = docsSettled.status === "fulfilled" ? docsSettled.value : [];

    let needsReview = review.filter(
      (r) => r.status === "pending" || r.status === "needs_review"
    ).length;
    if (needsReview === 0 && reviewSettled.status === "rejected" && posSettled.status === "fulfilled") {
      try {
        const p = await fetchPos({ page: 1, page_size: 500 });
        needsReview = p.items.filter(
          (x) => x.extraction_status === "needs_review" || x.extraction_status === "pending"
        ).length;
      } catch {
        needsReview = 0;
      }
    }

    return {
      po_count: pos.total,
      needs_review_count: needsReview,
      document_count: docs.length,
      category_count: categories.length,
      api_status: ready?.status,
      database_status: ready?.database,
    };
  }
}

export function postChat(
  question: string,
  sessionId?: string | null,
  init?: { signal?: AbortSignal }
): Promise<ChatResponse> {
  return mutateJson<ChatResponse>(
    "/api/chat",
    "POST",
    {
      question,
      session_id: sessionId || null,
    },
    init
  );
}

/** True when a fetch was cancelled via AbortController (Stop). */
export function isAbortError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const name = "name" in err ? String((err as { name?: unknown }).name) : "";
  return name === "AbortError" || name === "CanceledError";
}

export function fetchChatSessions(): Promise<ChatSessionSummary[]> {
  return getJson<ChatSessionSummary[]>("/api/chat/sessions");
}

export function fetchChatSession(sessionId: string): Promise<ChatSessionDetail> {
  return getJson<ChatSessionDetail>(
    `/api/chat/sessions/${encodeURIComponent(sessionId)}`
  );
}

export function deleteChatSession(sessionId: string): Promise<{ status: string; id: string }> {
  return mutateJson<{ status: string; id: string }>(
    `/api/chat/sessions/${encodeURIComponent(sessionId)}`,
    "DELETE"
  );
}

export type DriveSyncFileResult = {
  filename: string;
  drive_file_id?: string | null;
  status: string;
  job_id?: string | null;
  document_id?: string | null;
  message?: string | null;
  error?: string | null;
};

export type DriveSyncResponse = {
  folder_id: string;
  queued: number;
  updated?: number;
  duplicates: number;
  failed: number;
  skipped: number;
  files: DriveSyncFileResult[];
  excel_export_url: string;
  message: string;
};

export type DrivePingResponse = {
  configured: boolean;
  mode: string;
};

export function fetchDrivePing(): Promise<DrivePingResponse> {
  return getJson<DrivePingResponse>("/api/drive/ping");
}

export function syncDriveFolder(folderUrl: string): Promise<DriveSyncResponse> {
  return mutateJson<DriveSyncResponse>("/api/drive/sync", "POST", {
    folder_url: folderUrl,
    force_update: true,
  });
}

/** Preferred ingest: 5 agents × 5 PDFs → full header+lines + classification in DB. */
export type AgentExtractResponse = {
  agent_count: number;
  batch_size: number;
  total_files: number;
  succeeded: number;
  failed: number;
  skipped: number;
  elapsed_sec: number;
  message: string;
  results: Array<{
    agent_id: number;
    filename: string;
    status: string;
    po_number?: string | null;
    line_item_count?: number;
    error?: string | null;
  }>;
};

export function runAgentExtract(folderUrl: string): Promise<AgentExtractResponse> {
  return mutateJson<AgentExtractResponse>("/api/agents/extract", "POST", {
    folder_url: folderUrl,
    agent_count: 5,
    batch_size: 5,
    force_replace: true,
  });
}

export type CategoryOut = Category;

export type CategoryStatsResponse = {
  categories: Array<{ name: string; po_count: number; keywords?: string[] }>;
};

export function fetchCategoryStats(): Promise<CategoryStatsResponse> {
  return getJson<CategoryStatsResponse>("/api/categories/stats");
}

export function reclassifyAllPos(): Promise<{
  po_count: number;
  category_counts: Record<string, number>;
  message: string;
}> {
  return mutateJson("/api/categories/reclassify", "POST", {});
}

export function allPosExcelUrl(): string {
  // Single workbook: all Drive/DB POs, one row per PO, NA for blanks
  return `${API_BASE}/api/pos/exports/combined`;
}

export function perPoExcelZipUrl(regenerate = false): string {
  const q = regenerate ? "?regenerate=true" : "";
  return `${API_BASE}/api/pos/exports/zip${q}`;
}

export function postRfpMatch(text: string): Promise<RfpMatchResponse> {
  return mutateJson<RfpMatchResponse>("/api/rfp/match", "POST", { text });
}

export function rfpExportUrl(exportId?: string): string {
  if (exportId) {
    return `${API_BASE}/api/rfp/export?export_id=${encodeURIComponent(exportId)}`;
  }
  return `${API_BASE}/api/rfp/export`;
}

export { API_BASE };