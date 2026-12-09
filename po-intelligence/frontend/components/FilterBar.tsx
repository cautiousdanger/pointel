"use client";

import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { fetchCategories, type PoListParams } from "@/lib/api";

export type PoFilters = Omit<PoListParams, "page" | "page_size">;

type FilterBarProps = {
  filters: PoFilters;
  onChange: (next: PoFilters) => void;
  onSearch: () => void;
  onReset: () => void;
  loading?: boolean;
};

export const emptyPoFilters: PoFilters = {};

export function FilterBar({ filters, onChange, onSearch, onReset, loading }: FilterBarProps) {
  const set = (key: keyof PoFilters, value: string) => {
    onChange({ ...filters, [key]: value || undefined });
  };

  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: fetchCategories,
    staleTime: 60_000,
  });

  return (
    <section className="border border-[var(--line)] bg-white/80 p-4 backdrop-blur">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Customer">
          <Input
            value={filters.customer ?? ""}
            onChange={(e) => set("customer", e.target.value)}
            placeholder="Customer name"
          />
        </Field>
        <Field label="Category">
          <select
            className="flex h-10 w-full rounded-md border border-slate-200 bg-white px-3 text-sm"
            value={filters.technology ?? ""}
            onChange={(e) => set("technology", e.target.value)}
          >
            <option value="">All categories</option>
            {(categories.data || []).map((c) => (
              <option key={c.id} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="PO number">
          <Input
            value={filters.po_number ?? ""}
            onChange={(e) => set("po_number", e.target.value)}
            placeholder="Exact or partial"
          />
        </Field>
        <Field label="Full-text">
          <Input
            value={filters.q ?? ""}
            onChange={(e) => set("q", e.target.value)}
            placeholder="Terms, vendor, description…"
          />
        </Field>
        <Field label="Value min">
          <Input
            type="number"
            min={0}
            value={filters.value_min ?? ""}
            onChange={(e) => set("value_min", e.target.value)}
          />
        </Field>
        <Field label="Value max">
          <Input
            type="number"
            min={0}
            value={filters.value_max ?? ""}
            onChange={(e) => set("value_max", e.target.value)}
          />
        </Field>
        <Field label="Date from">
          <Input
            type="date"
            value={filters.date_from ?? ""}
            onChange={(e) => set("date_from", e.target.value)}
          />
        </Field>
        <Field label="Date to">
          <Input
            type="date"
            value={filters.date_to ?? ""}
            onChange={(e) => set("date_to", e.target.value)}
          />
        </Field>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button type="button" onClick={onSearch} disabled={loading}>
          {loading ? "Searching…" : "Search"}
        </Button>
        <Button type="button" variant="secondary" onClick={onReset} disabled={loading}>
          Reset
        </Button>
      </div>
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <Label>{label}</Label>
      <div className="mt-1">{children}</div>
    </div>
  );
}
