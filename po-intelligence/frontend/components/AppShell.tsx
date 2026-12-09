"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChatbotWidget } from "@/components/ChatbotWidget";
import { cn } from "@/lib/utils";

const TABS = [
  { href: "/", label: "Upload PO" },
  { href: "/history", label: "History" },
  { href: "/review", label: "Review" },
  { href: "/chat", label: "Chatbot" },
] as const;

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="min-h-screen">
      <header className="border-b border-[var(--line)] bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-5xl flex-col gap-4 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div>
            <p className="text-[10px] uppercase tracking-[0.2em] text-teal-600">PO Extract</p>
            <h1 className="font-display text-2xl text-slate-900">Purchase Order Upload</h1>
          </div>
          <nav className="flex flex-wrap items-center gap-2" aria-label="Main">
            {TABS.map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                className={cn(
                  "rounded-full border px-4 py-2 text-sm font-medium transition-colors",
                  isActive(pathname, href)
                    ? "border-teal-700 bg-teal-600 text-white shadow-sm"
                    : "border-teal-200 bg-white text-teal-800 hover:border-teal-400 hover:bg-teal-50"
                )}
              >
                {label}
              </Link>
            ))}
            <Link
              href="/chat"
              className="inline-flex items-center gap-1.5 rounded-full border border-teal-700 bg-teal-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-teal-800"
            >
              Chat
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6">{children}</main>
      <ChatbotWidget />
    </div>
  );
}
