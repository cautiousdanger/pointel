type PageHeaderProps = {
  title: string;
  description?: string;
};

export function PageHeader({ title, description }: PageHeaderProps) {
  return (
    <header className="mb-8 border-b border-[var(--line)] pb-6">
      <h1 className="font-display text-3xl text-brand-900">{title}</h1>
      {description ? <p className="mt-2 max-w-3xl text-sm text-[var(--muted)]">{description}</p> : null}
    </header>
  );
}