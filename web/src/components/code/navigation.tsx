"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/primitives";
import { QueryState } from "@/components/ui/states";
import { codeQuery, type Directory } from "@/lib/api/code";
import type { Topic } from "@/lib/api/understanding";
import styles from "./workspace.module.css";
const languageLabels: Record<string, string> = {
  python: "Py",
  typescript: "Ts",
  javascript: "Js",
  sql: "SQL",
  java: "J",
  json: "{}",
  markdown: "Md",
};

export function FeatureList({
  topics,
  open,
}: {
  topics: Topic[];
  open: (
    path: string,
    line?: number,
    end?: number,
    symbol?: string,
    topic?: string,
  ) => void;
}) {
  return (
    <ul className={styles.features}>
      {topics.slice(0, 18).map((t) => (
        <li key={t.id}>
          <strong>{t.title}</strong>
          <small>{t.basis}</small>
          {t.evidence.slice(0, 4).map((e) => (
            <button
              key={`${e.path}:${e.line}:${e.symbol_id}`}
              onClick={() =>
                open(e.path, e.line ?? 1, e.line ?? 1, e.symbol_id, t.id)
              }
            >
              {e.path}:{e.line ?? "—"}
            </button>
          ))}
        </li>
      ))}
    </ul>
  );
}

export function TreeDirectory({
  root,
  prefix,
  active,
  open,
  depth,
}: {
  root: string;
  prefix: string;
  active: string;
  open: (path: string) => void;
  depth: number;
}) {
  const [offset, setOffset] = useState(0),
    [expanded, setExpanded] = useState<string[]>([]);
  const directory = useQuery({
    queryKey: ["code-directory", root, prefix, offset, active],
    queryFn: ({ signal }) =>
      codeQuery<Directory>(
        root,
        "directory",
        { prefix, offset, limit: 60, focus: active },
        signal,
      ),
    gcTime: 0,
  });
  return (
    <QueryState query={directory}>
      {(data) => (
        <>
          <ul
            role={depth ? "group" : "tree"}
            aria-label={depth ? undefined : "Repository file tree"}
            className={styles.treeList}
          >
            {data.items.map((item) => {
              const folder = item.kind === "directory",
                shown =
                  folder &&
                  (expanded.includes(item.path) ||
                    (active.startsWith(item.path + "/") &&
                      !expanded.includes("!" + item.path)));
              function toggle() {
                if (folder)
                  setExpanded(
                    shown
                      ? [
                          ...expanded.filter((v) => v !== item.path),
                          "!" + item.path,
                        ]
                      : [
                          ...expanded.filter((v) => v !== "!" + item.path),
                          item.path,
                        ],
                  );
                else open(item.path);
              }
              return (
                <li
                  key={item.path}
                  role="treeitem"
                  tabIndex={0}
                  aria-level={depth + 1}
                  aria-label={item.name}
                  aria-description={
                    folder
                      ? undefined
                      : `${item.language ?? "unknown"} · ${item.category ?? "unknown"} · ${item.content_status ?? "unknown"}`
                  }
                  title={item.path}
                  data-source-path={item.path}
                  aria-selected={!folder && active === item.path}
                  aria-expanded={folder ? shown : undefined}
                  onClick={(event) => {
                    if (
                      (event.target as HTMLElement).closest(
                        '[role="treeitem"]',
                      ) === event.currentTarget
                    )
                      toggle();
                  }}
                  onKeyDown={(event) => {
                    if (
                      (event.target as HTMLElement).closest(
                        '[role="treeitem"]',
                      ) !== event.currentTarget
                    )
                      return;
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      toggle();
                    }
                    if (
                      folder &&
                      (event.key === "ArrowRight" || event.key === "ArrowLeft")
                    ) {
                      event.preventDefault();
                      setExpanded(
                        event.key === "ArrowRight"
                          ? [
                              ...expanded.filter((v) => v !== "!" + item.path),
                              item.path,
                            ]
                          : [
                              ...expanded.filter((v) => v !== item.path),
                              "!" + item.path,
                            ],
                      );
                    }
                  }}
                >
                  <div
                    className={styles.treeItem}
                    data-selected={!folder && active === item.path}
                    style={{ paddingLeft: 12 + Math.min(depth, 10) * 12 }}
                  >
                    <span aria-hidden>
                      {folder
                        ? shown
                          ? "⌄"
                          : "›"
                        : (languageLabels[item.language ?? ""] ?? "·")}
                    </span>
                    <span>{item.name}</span>
                    {folder ? (
                      <small>{item.files}</small>
                    ) : (
                      item.content_status &&
                      item.content_status !== "stored" && (
                        <small>
                          {item.content_status === "secret_excluded"
                            ? "Withheld"
                            : item.content_status.replaceAll("_", " ")}
                        </small>
                      )
                    )}
                  </div>
                  {shown && depth >= 64 && (
                    <p>
                      Tree expansion is limited to 64 levels. Use path search to
                      open deeper source.
                    </p>
                  )}
                  {shown && depth < 64 && (
                    <TreeDirectory
                      root={root}
                      prefix={item.path}
                      active={active}
                      open={open}
                      depth={depth + 1}
                    />
                  )}
                </li>
              );
            })}
          </ul>
          {data.total === 0 && <p>No stored entries in this directory.</p>}
          {data.total > 60 && (
            <div className={styles.treePaging}>
              <Button
                size="sm"
                disabled={!offset}
                onClick={() => setOffset(Math.max(0, offset - 60))}
              >
                Previous entries
              </Button>
              <Button
                size="sm"
                disabled={offset + 60 >= data.total}
                onClick={() => setOffset(offset + 60)}
              >
                Next entries
              </Button>
              <small>
                {offset + 1}–{Math.min(offset + 60, data.total)} of {data.total}
              </small>
            </div>
          )}
        </>
      )}
    </QueryState>
  );
}
