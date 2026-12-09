import type { ReactNode } from "react";

export function PageHeader({ title, description, actions, status }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; status?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-6">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-[28px] font-medium leading-tight tracking-[-0.045em] text-fg md:text-[34px]">{title}</h1>
          {status}
        </div>
        {description && <p className="mt-2 max-w-3xl text-[13px] leading-5 text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Section({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="space-y-3.5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold tracking-[-0.01em] text-fg">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}
