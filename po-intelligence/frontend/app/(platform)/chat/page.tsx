"use client";

import { FormEvent, useRef, useState } from "react";
import { Loader2, Send, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ChatMarkdown } from "@/components/ChatMarkdown";
import { isAbortError, postChat, type PoListItem } from "@/lib/api";

type Msg = { role: "user" | "bot"; text: string; rows?: PoListItem[] };

export default function ChatPage() {
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const [messages, setMessages] = useState<Msg[]>([
    {
      role: "bot",
      text:
        "Ask about POs in the database — service type, amount, PO number, date range, contract period, vendor, or customer.",
    },
  ]);

  function stopAsk() {
    abortRef.current?.abort();
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const q = input.trim();
    if (!q || busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setInput("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    try {
      const res = await postChat(q, null, { signal: controller.signal });
      setMessages((m) => [...m, { role: "bot", text: res.answer, rows: res.rows?.slice(0, 12) }]);
    } catch (err) {
      if (isAbortError(err)) {
        setMessages((m) => [
          ...m,
          { role: "bot", text: "_Stopped._ You can ask again anytime." },
        ]);
      } else {
        setMessages((m) => [
          ...m,
          { role: "bot", text: err instanceof Error ? err.message : "Chat failed" },
        ]);
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex min-h-[70vh] max-w-3xl flex-col gap-4">
      <div>
        <p className="text-xs font-semibold uppercase tracking-wider text-teal-700">PO Chatbot</p>
        <h2 className="mt-1 font-display text-2xl text-slate-900">Ask anything about your POs</h2>
        <p className="mt-1 text-sm text-slate-600">
          Answers come only from extracted rows in Postgres (same data as Excel export).
        </p>
      </div>

      <div className="flex flex-1 flex-col overflow-hidden rounded-2xl border border-teal-100 bg-white shadow-sm">
        <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 p-4">
          {messages.map((msg, i) => (
            <div
              key={`${msg.role}-${i}`}
              className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-sm ${
                msg.role === "user"
                  ? "ml-auto whitespace-pre-wrap bg-teal-600 text-white"
                  : "mr-auto border border-slate-200 bg-white text-slate-800"
              }`}
            >
              {msg.role === "bot" ? (
                <ChatMarkdown content={msg.text} />
              ) : (
                msg.text
              )}
              {msg.rows && msg.rows.length > 0 ? (
                <ul className="mt-2 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-600">
                  {msg.rows.map((r) => (
                    <li
                      key={r.id}
                      className={
                        msg.rows!.length === 1
                          ? "rounded-md bg-teal-50 px-2 py-1.5 text-teal-950 ring-1 ring-teal-200"
                          : undefined
                      }
                    >
                      {msg.rows!.length === 1 ? (
                        <span className="mb-0.5 block text-[10px] font-semibold uppercase tracking-wide text-teal-700">
                          Matched PO
                        </span>
                      ) : null}
                      <span className="font-semibold text-slate-900">{r.po_number}</span>
                      {r.customer_name ? ` · ${r.customer_name}` : ""}
                      {r.vendor_name ? ` · ${r.vendor_name}` : ""}
                      {r.grand_total != null ? ` · ${r.grand_total} ${r.currency ?? ""}` : ""}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ))}
          {busy ? (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Searching...
              <button
                type="button"
                onClick={stopAsk}
                className="ml-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
              >
                Stop
              </button>
            </div>
          ) : null}
        </div>
        <form onSubmit={onSubmit} className="flex gap-2 border-t border-slate-200 p-3">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="e.g. Show AMC POs from Jan to Dec 2026"
            className="flex-1 rounded-xl border border-slate-200 px-3 py-2.5 text-sm outline-none focus:ring-2 focus:ring-teal-300"
            disabled={busy}
          />
          {busy ? (
            <Button
              type="button"
              title="Stop generating"
              onClick={stopAsk}
              className="rounded-xl bg-rose-600 hover:bg-rose-700"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              <span className="sr-only">Stop</span>
            </Button>
          ) : (
            <Button type="submit" disabled={!input.trim()} className="rounded-xl bg-teal-700">
              <Send className="h-4 w-4" />
            </Button>
          )}
        </form>
      </div>
    </div>
  );
}
