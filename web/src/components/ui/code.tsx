import { cn } from "@/lib/utils";

export function CodeBlock({ children, className, label }: { children: string; className?: string; label?: string }) {
  return (
    <pre aria-label={label} tabIndex={0} className={cn("max-h-[480px] overflow-auto rounded-md border border-border bg-code p-3 font-mono text-xs leading-5 text-fg", className)}>
      <code>{children}</code>
    </pre>
  );
}

export function JsonView({ value, label }: { value: unknown; label?: string }) {
  return <CodeBlock label={label}>{JSON.stringify(value, null, 2)}</CodeBlock>;
}

/** A unified diff rendered line by line (additions, deletions, hunk headers). Text only: nothing is executed. */
export function DiffView({ diff, path }: { diff: string; path: string }) {
  const lines = diff.replace(/\n$/, "").split("\n");
  return (
    <figure className="overflow-hidden rounded-md border border-border">
      <figcaption className="border-b border-border bg-surface-2 px-3 py-1.5 font-mono text-xs text-fg">{path}</figcaption>
      <pre tabIndex={0} aria-label={`Diff of ${path}`} className="max-h-[480px] overflow-auto bg-code py-1 font-mono text-xs leading-5">
        {lines.map((line, i) => {
          const kind = i<2 && (line.startsWith("+++") || line.startsWith("---")) ? "meta" : line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "ctx";
          return (
            <div
              key={i}
              className={cn(
                "px-3 whitespace-pre",
                kind === "add" && "bg-[var(--diff-add)] text-success",
                kind === "del" && "bg-[var(--diff-del)] text-danger",
                kind === "hunk" && "text-info",
                kind === "meta" && "text-subtle",
              )}
            >
              <span className="sr-only">{kind === "add" ? "added: " : kind === "del" ? "removed: " : ""}</span>
              {line || " "}
            </div>
          );
        })}
      </pre>
    </figure>
  );
}
