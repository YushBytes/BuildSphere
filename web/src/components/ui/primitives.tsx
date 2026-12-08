"use client";

import { Check, Copy } from "lucide-react";
import Link from "next/link";
import { type ButtonHTMLAttributes, type ReactNode, useState } from "react";

import { labelOf, type Tone, toneOf } from "@/lib/status";
import { cn } from "@/lib/utils";

const TONE_CLASS: Record<Tone, string> = {
  success: "text-success bg-success-bg border-success/25",
  danger: "text-danger bg-danger-bg border-danger/25",
  warning: "text-warning bg-warning-bg border-warning/25",
  info: "text-info bg-info-bg border-info/25",
  neutral: "text-neutral bg-neutral-bg border-border",
  incomplete: "text-incomplete bg-incomplete-bg border-incomplete/25",
  accent: "text-accent bg-accent-bg border-accent/25",
};
const TONE_TEXT: Record<Tone, string> = {
  success: "text-success",
  danger: "text-danger",
  warning: "text-warning",
  info: "text-info",
  neutral: "text-fg",
  incomplete: "text-incomplete",
  accent: "text-accent",
};
const DOT_CLASS: Record<Tone, string> = {
  success: "bg-success",
  danger: "bg-danger",
  warning: "bg-warning",
  info: "bg-info",
  neutral: "bg-neutral",
  incomplete: "bg-incomplete",
  accent: "bg-accent",
};

export function Badge({ tone = "neutral", children, className, title }: { tone?: Tone; children: ReactNode; className?: string; title?: string }) {
  return (
    <span title={title} className={cn("inline-flex items-center gap-1.5 rounded-sm border px-1.5 py-0.5 text-[11px] font-medium leading-4 whitespace-nowrap", TONE_CLASS[tone], className)}>
      {children}
    </span>
  );
}

/** The state of something, under its real name. `live` marks states that are still changing. */
export function StatusBadge({ status, label, className }: { status: string | null | undefined; label?: string; className?: string }) {
  const tone = toneOf(status);
  return (
    <Badge tone={tone} className={className} title={status ?? undefined}>
      <span aria-hidden className={cn("size-1.5 rounded-full", DOT_CLASS[tone], tone === "info" && "bs-live")} />
      {label ?? labelOf(status)}
    </Badge>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-accent-contrast hover:bg-accent-strong border-transparent font-semibold shadow-sm hover:shadow-md",
  secondary: "bg-surface text-fg hover:bg-surface-2 border-border hover:border-border-strong",
  ghost: "bg-transparent text-muted hover:text-fg hover:bg-surface-2 border-transparent",
  danger: "bg-danger-bg text-danger hover:bg-danger/20 border-danger/40 font-medium",
};

export function Button({ variant = "secondary", size = "md", className, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  return (
    <button
      type="button"
      {...props}
      className={cn(
        "inline-flex min-h-[44px] sm:min-h-0 items-center justify-center gap-1.5 rounded-lg border transition-[background-color,border-color,color,box-shadow,transform] disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-2.5 text-xs" : "h-9 px-3.5 text-[13px]",
        VARIANT[variant],
        className,
      )}
    >
      {children}
    </button>
  );
}

export function ButtonLink({ href, variant = "secondary", children, className }: { href: string; variant?: Variant; children: ReactNode; className?: string }) {
  return (
    <Link href={href} className={cn("inline-flex h-9 items-center gap-1.5 rounded-lg border px-3.5 text-[13px] transition-colors", VARIANT[variant], className)}>
      {children}
    </Link>
  );
}

export function Panel({ title, description, actions, children, className, bodyClassName, id }: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  id?: string;
}) {
  return (
    <section aria-labelledby={title && id ? `${id}-title` : undefined} className={cn("rounded-xl border border-border bg-surface shadow-[0_1px_1px_rgba(0,0,0,0.05)]", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-3.5">
          <div className="min-w-0">
            {title && <h2 id={id ? `${id}-title` : undefined} className="text-sm font-semibold tracking-[-0.01em] text-fg">{title}</h2>}
            {description && <p className="mt-1 text-[13px] leading-5 text-muted">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cn("p-5", bodyClassName)}>{children}</div>
    </section>
  );
}

export function Hash({ value, length = 12, label }: { value: string | null | undefined; length?: number; label?: string }) {
  const [copied, setCopied] = useState(false);
  if (!value) return <span className="text-subtle">—</span>;
  return (
    <span className="inline-flex items-center gap-1 font-mono text-xs text-fg">
      <span title={value}>{value.length > length ? value.slice(0, length) : value}</span>
      <button
        type="button"
        className="rounded p-0.5 text-subtle hover:text-fg"
        aria-label={`Copy ${label ?? "value"}`}
        onClick={() => {
          void navigator.clipboard?.writeText(value).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1200);
          });
        }}
      >
        {copied ? <Check className="size-3" aria-hidden /> : <Copy className="size-3" aria-hidden />}
      </button>
    </span>
  );
}

export function KeyValue({ items, columns = 2 }: { items: [ReactNode, ReactNode][]; columns?: 1 | 2 | 3 }) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-2.5", columns === 1 ? "grid-cols-1" : columns === 2 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3")}>
      {items.map(([k, v], i) => (
        <div key={i} className="min-w-0">
          <dt className="text-[11px] uppercase tracking-wide text-subtle">{k}</dt>
          <dd className="mt-0.5 truncate text-[13px] text-fg">{v ?? <span className="text-subtle">—</span>}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Stat({ label, value, hint, tone, href }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone; href?: string }) {
  const body = (
    <div className="rounded-xl border border-border bg-surface px-4 py-4 transition-colors hover:border-border-strong">
      <div className="text-[11px] uppercase tracking-wide text-subtle">{label}</div>
      <div className={cn("tabular mt-2 text-[27px] font-semibold leading-none tracking-[-0.04em]", tone ? TONE_TEXT[tone] : "text-fg")}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-muted">{hint}</div>}
    </div>
  );
  return href ? <Link href={href} className="block rounded-lg">{body}</Link> : body;
}

export function Notice({ tone = "info", title, children, className }: { tone?: Tone; title?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <div role={tone === "danger" ? "alert" : "note"} className={cn("rounded-md border px-3 py-2 text-[13px]", TONE_CLASS[tone], className)}>
      {title && <div className="font-medium">{title}</div>}
      {children && <div className={cn(title ? "mt-0.5" : null, "text-fg/90")}>{children}</div>}
    </div>
  );
}
