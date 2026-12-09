"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  History,
  Loader2,
  MessageCircle,
  Plus,
  Send,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ChatMarkdown } from "@/components/ChatMarkdown";
import {
  deleteChatSession,
  fetchChatSession,
  fetchChatSessions,
  isAbortError,
  postChat,
  type ChatSessionSummary,
  type PoListItem,
} from "@/lib/api";

type Msg = {
  id: string;
  role: "user" | "bot";
  text: string;
  rows?: PoListItem[];
};

const WELCOME: Msg = {
  id: "welcome",
  role: "bot",
  text:
    "Ask about POs saved from Drive or upload — PO number, date range, service type, amount, contract period, vendor, or customer.",
};

const SUGGESTIONS = [
  "What is the amount on the GPU server PO?",
  "Show PO number PO-NSEIL",
  "List AMC / support service POs",
  "POs from 2026-01-01 to 2026-12-31",
];

export function ChatbotWidget() {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<Msg[]>([WELCOME]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [view, setView] = useState<"chat" | "history">("chat");
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open, view]);

  const loadHistory = useCallback(async () => {
    setHistoryBusy(true);
    setHistoryError(null);
    try {
      const rows = await fetchChatSessions();
      setSessions(rows);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to load history");
    } finally {
      setHistoryBusy(false);
    }
  }, []);

  useEffect(() => {
    if (open && view === "history") {
      void loadHistory();
    }
  }, [open, view, loadHistory]);

  function stopAsk() {
    abortRef.current?.abort();
  }

  function startNewChat() {
    abortRef.current?.abort();
    abortRef.current = null;
    setBusy(false);
    setSessionId(null);
    setMessages([WELCOME]);
    setView("chat");
  }

  async function openSession(id: string) {
    setHistoryBusy(true);
    setHistoryError(null);
    try {
      const detail = await fetchChatSession(id);
      setSessionId(detail.id);
      const mapped: Msg[] = detail.messages.map((m) => ({
        id: m.id,
        role: m.role === "user" ? "user" : "bot",
        text: m.content,
      }));
      setMessages(mapped.length ? mapped : [WELCOME]);
      setView("chat");
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Failed to open chat");
    } finally {
      setHistoryBusy(false);
    }
  }

  async function removeSession(id: string) {
    if (!window.confirm("Delete this chat from history and the database?")) return;
    setHistoryBusy(true);
    try {
      await deleteChatSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (sessionId === id) {
        startNewChat();
      }
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setHistoryBusy(false);
    }
  }

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setInput("");
    setMessages((m) => [...m, { id: `u-${Date.now()}`, role: "user", text: q }]);
    try {
      const res = await postChat(q, sessionId, { signal: controller.signal });
      if (res.session_id) setSessionId(res.session_id);
      setMessages((m) => [
        ...m,
        {
          id: `b-${Date.now()}`,
          role: "bot",
          text: res.answer,
          rows: res.rows?.slice(0, 8),
        },
      ]);
    } catch (err) {
      if (isAbortError(err)) {
        setMessages((m) => [
          ...m,
          {
            id: `s-${Date.now()}`,
            role: "bot",
            text: "_Stopped._ You can ask again anytime.",
          },
        ]);
      } else {
        setMessages((m) => [
          ...m,
          {
            id: `e-${Date.now()}`,
            role: "bot",
            text: err instanceof Error ? err.message : "Chat failed. Try again.",
          },
        ]);
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void ask(input);
  }

  return (
    <>
      <button
        type="button"
        aria-label="Open PO chatbot"
        title="PO Chatbot"
        onClick={() => setOpen((v) => !v)}
        className="fixed bottom-6 right-6 z-[9999] flex h-14 w-14 items-center justify-center rounded-full bg-teal-700 text-white shadow-xl shadow-teal-900/30 ring-4 ring-white transition hover:scale-105 hover:bg-teal-800 focus:outline-none focus:ring-2 focus:ring-teal-400"
      >
        {open ? <X className="h-6 w-6" /> : <MessageCircle className="h-6 w-6" />}
        <span className="sr-only">Open PO chatbot</span>
      </button>

      {open ? (
        <div className="fixed bottom-24 right-4 z-50 flex h-[min(720px,85vh)] w-[min(640px,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-2xl border border-teal-100 bg-white shadow-2xl">
          <div className="flex items-start justify-between gap-2 bg-teal-700 px-4 py-3 text-white">
            <div className="min-w-0">
              <p className="text-sm font-semibold">PO Chatbot</p>
              <p className="text-xs text-teal-100">
                {view === "history"
                  ? "Saved chats in Postgres — size shown per conversation"
                  : "DB retrieve-first · Ollama answers from that context only"}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              {view === "chat" ? (
                <>
                  <button
                    type="button"
                    title="New chat"
                    onClick={startNewChat}
                    className="rounded-lg p-1.5 hover:bg-teal-600"
                  >
                    <Plus className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    title="Chat history"
                    onClick={() => setView("history")}
                    className="rounded-lg p-1.5 hover:bg-teal-600"
                  >
                    <History className="h-4 w-4" />
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  title="Back to chat"
                  onClick={() => setView("chat")}
                  className="rounded-lg p-1.5 hover:bg-teal-600"
                >
                  <ArrowLeft className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>

          {view === "history" ? (
            <div className="flex flex-1 flex-col overflow-hidden bg-slate-50">
              <div className="flex items-center justify-between border-b border-slate-200 bg-white px-3 py-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Chat history
                </p>
                <button
                  type="button"
                  onClick={startNewChat}
                  className="inline-flex items-center gap-1 rounded-lg bg-teal-50 px-2 py-1 text-xs font-medium text-teal-800 hover:bg-teal-100"
                >
                  <Plus className="h-3.5 w-3.5" />
                  New
                </button>
              </div>
              <div className="flex-1 overflow-y-auto px-2 py-2">
                {historyBusy && !sessions.length ? (
                  <div className="flex items-center gap-2 px-2 py-6 text-xs text-slate-500">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Loading history…
                  </div>
                ) : null}
                {historyError ? (
                  <p className="px-2 py-2 text-xs text-rose-700">{historyError}</p>
                ) : null}
                {!historyBusy && !sessions.length && !historyError ? (
                  <p className="px-2 py-6 text-center text-xs text-slate-500">
                    No saved chats yet. Ask a question to create one.
                  </p>
                ) : null}
                <ul className="space-y-1.5">
                  {sessions.map((s) => (
                    <li
                      key={s.id}
                      className="group flex items-start gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2.5 shadow-sm"
                    >
                      <button
                        type="button"
                        onClick={() => void openSession(s.id)}
                        className="min-w-0 flex-1 text-left"
                        disabled={historyBusy}
                      >
                        <p className="truncate text-sm font-medium text-slate-900">{s.title}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">
                          {new Date(s.updated_at).toLocaleString()} ·{" "}
                          <span className="font-semibold text-teal-800">{s.size_label}</span>
                        </p>
                      </button>
                      <button
                        type="button"
                        title="Delete chat from database"
                        onClick={() => void removeSession(s.id)}
                        disabled={historyBusy}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-700"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          ) : (
            <>
              <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50 px-3 py-3">
                {messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`max-w-[96%] rounded-2xl px-3.5 py-2.5 text-sm ${
                      msg.role === "user"
                        ? "ml-auto whitespace-pre-wrap bg-teal-600 text-white"
                        : "mr-auto w-full border border-slate-200 bg-white text-slate-800"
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
                            {r.grand_total != null
                              ? ` · ${r.grand_total} ${r.currency ?? ""}`
                              : ""}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ))}
                {busy ? (
                  <div className="flex items-center gap-2 text-xs text-slate-500">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Searching POs…
                    <button
                      type="button"
                      onClick={stopAsk}
                      className="ml-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
                    >
                      Stop
                    </button>
                  </div>
                ) : null}
                <div ref={bottomRef} />
              </div>

              {!messages.some((m) => m.role === "user") ? (
                <div className="flex flex-wrap gap-1.5 border-t border-slate-100 bg-white px-3 py-2">
                  {SUGGESTIONS.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => void ask(s)}
                      className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-1 text-[11px] text-teal-900 hover:bg-teal-100"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              ) : null}

              <form
                onSubmit={onSubmit}
                className="flex gap-2 border-t border-slate-200 bg-white p-3"
              >
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="PO number, date, service, amount..."
                  className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-teal-300"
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
                  <Button
                    type="submit"
                    disabled={!input.trim()}
                    className="rounded-xl bg-teal-700 hover:bg-teal-800"
                  >
                    <Send className="h-4 w-4" />
                  </Button>
                )}
              </form>
            </>
          )}
        </div>
      ) : null}
    </>
  );
}
