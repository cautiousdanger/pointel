import { NextRequest, NextResponse } from "next/server";

/**
 * Same-origin API proxy → FastAPI backend.
 * Replaces Next.js rewrites for /api/* so long Ollama chat requests
 * do not hit the rewrite proxy socket hang-up (500).
 */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

const TARGET = (process.env.API_PROXY_TARGET || "http://backend:8000").replace(
  /\/$/,
  ""
);

async function proxy(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const incoming = new URL(req.url);
  const targetUrl = `${TARGET}/api/${path.join("/")}${incoming.search}`;

  const headers = new Headers();
  const pass = ["content-type", "accept", "authorization"];
  for (const name of pass) {
    const value = req.headers.get(name);
    if (value) headers.set(name, value);
  }

  const method = req.method.toUpperCase();
  const init: RequestInit = {
    method,
    headers,
    cache: "no-store",
    // Long-running chat / Drive sync / OCR-related waits
    signal: AbortSignal.timeout(300_000),
  };

  if (method !== "GET" && method !== "HEAD") {
    const buf = await req.arrayBuffer();
    if (buf.byteLength > 0) {
      init.body = buf;
    }
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const out = new Headers();
    const contentType = upstream.headers.get("content-type");
    if (contentType) out.set("content-type", contentType);
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) out.set("content-disposition", disposition);
    const body = await upstream.arrayBuffer();
    return new NextResponse(body, { status: upstream.status, headers: out });
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error("[api-proxy]", method, targetUrl, message);
    return NextResponse.json(
      { detail: `Backend proxy failed: ${message}` },
      { status: 502 }
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = proxy;
