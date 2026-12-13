"use client";

import { useEffect, useRef } from "react";
import {
  EditorState,
  StateEffect,
  StateField,
  type Extension,
} from "@codemirror/state";
import {
  EditorView,
  keymap,
  lineNumbers,
  highlightActiveLineGutter,
  Decoration,
  drawSelection,
  type DecorationSet,
} from "@codemirror/view";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import {
  search,
  searchKeymap,
  SearchQuery,
  setSearchQuery,
  getSearchQuery,
  findNext,
  findPrevious,
  closeSearchPanel,
} from "@codemirror/search";
import { tags } from "@lezer/highlight";

async function languageExtension(
  language: string,
  path: string,
): Promise<Extension> {
  switch (language) {
    case "python":
      return (await import("@codemirror/lang-python")).python();
    case "javascript":
    case "typescript":
      return (await import("@codemirror/lang-javascript")).javascript({
        typescript: language === "typescript",
        jsx: /\.[jt]sx$/.test(path),
      });
    case "sql":
      return (await import("@codemirror/lang-sql")).sql();
    case "json":
      return (await import("@codemirror/lang-json")).json();
    case "markdown":
      return (await import("@codemirror/lang-markdown")).markdown();
    default:
      return [];
  }
}

/** Literal-only find over this bounded excerpt; avoids unsafe user regular expressions. */
function literalFindPanel(view: EditorView) {
  const controller = new AbortController(),
    dom = document.createElement("div"),
    input = document.createElement("input");
  dom.className = "cm-search";
  input.type = "text";
  input.name = "search";
  input.className = "cm-textfield";
  input.setAttribute("aria-label", "Find");
  input.setAttribute("main-field", "true");
  input.placeholder = "Find in loaded range";
  input.value = getSearchQuery(view.state).search;
  input.addEventListener(
    "input",
    () =>
      view.dispatch({
        effects: setSearchQuery.of(
          new SearchQuery({
            search: input.value,
            regexp: false,
            literal: true,
          }),
        ),
      }),
    { signal: controller.signal },
  );
  dom.addEventListener(
    "keydown",
    (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        closeSearchPanel(view);
        view.focus();
      }
      if (event.key === "Enter") {
        event.preventDefault();
        (event.shiftKey ? findPrevious : findNext)(view);
      }
    },
    { signal: controller.signal },
  );
  dom.append(input);
  for (const [label, command] of [
    ["Previous match", findPrevious],
    ["Next match", findNext],
    ["Close find", closeSearchPanel],
  ] as const) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.className = "cm-button";
    button.addEventListener("click", () => command(view), {
      signal: controller.signal,
    });
    dom.append(button);
  }
  const note = document.createElement("span");
  note.textContent = "Loaded range · literal search";
  dom.append(note);
  return {
    dom,
    top: true,
    mount() {
      input.focus();
      input.select();
    },
    destroy() {
      controller.abort();
    },
  };
}

const theme = EditorView.theme({
  "&": {
    backgroundColor: "var(--code-bg)",
    color: "var(--fg)",
    borderRadius: "8px",
    border: "1px solid var(--border)",
  },
  "&.cm-focused": { outline: "2px solid var(--focus)" },
  ".cm-content": {
    fontFamily: "var(--font-mono)",
    fontSize: "12px",
    padding: "8px 0",
  },
  ".cm-scroller": { overflow: "auto", maxHeight: "480px" },
  ".cm-gutters": {
    backgroundColor: "var(--surface-2)",
    color: "var(--muted)",
    borderRight: "1px solid var(--border)",
  },
  ".cm-activeLineGutter": { backgroundColor: "var(--accent-bg)" },
  ".cm-panels": { backgroundColor: "var(--surface)", color: "var(--fg)" },
  ".cm-textfield": {
    backgroundColor: "var(--surface-2)",
    color: "var(--fg)",
    border: "1px solid var(--border)",
  },
  ".cm-button": { background: "var(--surface-2)", color: "var(--fg)" },
  ".cm-searchMatch": {
    backgroundColor: "var(--accent-bg)",
    outline: "1px solid var(--accent)",
  },
});
const highlighting = syntaxHighlighting(
  HighlightStyle.define([
    { tag: tags.keyword, color: "var(--accent)" },
    { tag: [tags.string, tags.regexp], color: "var(--success)" },
    { tag: [tags.number, tags.bool, tags.null], color: "var(--warning)" },
    { tag: tags.comment, color: "var(--muted)" },
    { tag: [tags.typeName, tags.className], color: "var(--info)" },
  ]),
);

const markSourceRange = StateEffect.define<{ first: number; last: number }>();
const sourceHighlight = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(value, transaction) {
    for (const effect of transaction.effects) {
      if (effect.is(markSourceRange)) {
        const { first, last } = effect.value;
        const marks = [];
        for (
          let line = Math.max(1, first);
          line <= Math.min(last, transaction.state.doc.lines);
          line++
        ) {
          marks.push(
            Decoration.line({ class: "bs-selected-source-line" }).range(
              transaction.state.doc.line(line).from,
            ),
          );
        }
        return Decoration.set(marks);
      }
    }
    return value.map(transaction.changes);
  },
  provide: (field) => EditorView.decorations.from(field),
});

export default function SourceEditor({
  code,
  path,
  language,
  startLine,
  workspace = false,
  wrap = false,
  fontSize = 15,
  selectedRange,
  onSelection,
}: {
  code: string;
  path: string;
  language: string;
  startLine: number;
  workspace?: boolean;
  wrap?: boolean;
  fontSize?: number;
  selectedRange?: { start: number; end: number };
  onSelection?: (start: number, end: number, text: string) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const current = useRef<EditorView | null>(null);
  const callback = useRef(onSelection);
  const target = useRef(selectedRange);
  const selectedStart = selectedRange?.start,
    selectedEnd = selectedRange?.end;
  useEffect(() => {
    callback.current = onSelection;
  }, [onSelection]);
  useEffect(() => {
    target.current =
      selectedStart !== undefined && selectedEnd !== undefined
        ? { start: selectedStart, end: selectedEnd }
        : undefined;
    if (current.current) highlight(current.current, target.current, startLine);
  }, [selectedStart, selectedEnd, startLine]);
  useEffect(() => {
    let disposed = false;
    let editor: EditorView | null = null;
    async function mount() {
      const began = performance.now();
      let languageSupport: Extension = [];
      try {
        languageSupport = await languageExtension(language, path);
      } catch {
        /* Inert plain text remains available. */
      }
      if (disposed || !host.current) return;
      const languageReady = performance.now();
      editor = new EditorView({
        parent: host.current,
        state: EditorState.create({
          doc: code,
          extensions: [
            EditorState.readOnly.of(true),
            EditorView.editable.of(false),
            EditorView.contentAttributes.of({
              "aria-label": `Source of ${path}`,
              "aria-readonly": "true",
              tabindex: "0",
            }),
            lineNumbers({
              formatNumber: (line) => String(line + startLine - 1),
            }),
            highlightActiveLineGutter(),
            keymap.of(searchKeymap),
            search({
              top: true,
              ...(workspace ? { createPanel: literalFindPanel } : {}),
            }),
            drawSelection(),
            theme,
            highlighting,
            languageSupport,
            sourceHighlight,
            ...(wrap ? [EditorView.lineWrapping] : []),
            ...(workspace
              ? [
                  EditorView.theme({
                    "&": {
                      border: "none",
                      borderRadius: "0",
                      minHeight: "55vh",
                    },
                    ".cm-content": {
                      fontSize: `${fontSize}px`,
                      lineHeight: "1.8",
                      padding: "18px 0",
                    },
                    ".cm-scroller": { maxHeight: "68vh" },
                    ".cm-selectionBackground": {
                      backgroundColor: "var(--accent-bg) !important",
                    },
                  }),
                ]
              : []),
            EditorView.updateListener.of((update) => {
              if (update.selectionSet) {
                const range = update.state.selection.main;
                callback.current?.(
                  startLine + update.state.doc.lineAt(range.from).number - 1,
                  startLine +
                    update.state.doc.lineAt(Math.max(range.from, range.to - 1))
                      .number -
                    1,
                  update.state.sliceDoc(range.from, range.to),
                );
              }
            }),
          ],
        }),
      });
      current.current = editor;
      host.current.dataset.languageReadyMs = (languageReady - began).toFixed(3);
      host.current.dataset.editorConstructMs = (
        performance.now() - languageReady
      ).toFixed(3);
      host.current.dataset.highlighting =
        Array.isArray(languageSupport) && languageSupport.length === 0
          ? "plain"
          : "syntax";
      highlight(editor, target.current, startLine);
    }
    void mount();
    return () => {
      disposed = true;
      current.current = null;
      editor?.destroy();
    };
  }, [code, path, language, startLine, workspace, wrap, fontSize]);
  return <div ref={host} />;
}
function highlight(
  view: EditorView,
  range: { start: number; end: number } | undefined,
  startLine: number,
) {
  if (!range) return;
  const first = Math.max(1, range.start - startLine + 1),
    last = Math.min(view.state.doc.lines, range.end - startLine + 1);
  if (first > last || first > view.state.doc.lines) return;
  view.dispatch({
    effects: [
      markSourceRange.of({ first, last }),
      EditorView.scrollIntoView(view.state.doc.line(first).from, {
        y: "center",
      }),
    ],
  });
}
