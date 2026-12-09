"use client";

import { useEffect, useRef } from "react";
import { EditorState, type Extension } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, highlightActiveLineGutter } from "@codemirror/view";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { search, searchKeymap } from "@codemirror/search";
import { tags } from "@lezer/highlight";

async function languageExtension(language: string, path: string): Promise<Extension> {
  switch (language) {
    case "python": return (await import("@codemirror/lang-python")).python();
    case "javascript":
    case "typescript": return (await import("@codemirror/lang-javascript")).javascript({
      typescript:language === "typescript",jsx:/\.[jt]sx$/.test(path),
    });
    case "sql": return (await import("@codemirror/lang-sql")).sql();
    case "json": return (await import("@codemirror/lang-json")).json();
    case "markdown": return (await import("@codemirror/lang-markdown")).markdown();
    default: return [];
  }
}

const theme = EditorView.theme({
  "&":{backgroundColor:"var(--code-bg)",color:"var(--fg)",borderRadius:"8px",border:"1px solid var(--border)"},
  "&.cm-focused":{outline:"2px solid var(--focus)"},
  ".cm-content":{fontFamily:"var(--font-mono)",fontSize:"12px",padding:"8px 0"},
  ".cm-scroller":{overflow:"auto",maxHeight:"480px"},
  ".cm-gutters":{backgroundColor:"var(--surface-2)",color:"var(--muted)",borderRight:"1px solid var(--border)"},
  ".cm-activeLineGutter":{backgroundColor:"var(--accent-bg)"},
  ".cm-panels":{backgroundColor:"var(--surface)",color:"var(--fg)"},
  ".cm-textfield":{backgroundColor:"var(--surface-2)",color:"var(--fg)",border:"1px solid var(--border)"},
  ".cm-button":{background:"var(--surface-2)",color:"var(--fg)"},
  ".cm-searchMatch":{backgroundColor:"var(--accent-bg)",outline:"1px solid var(--accent)"},
});
const highlighting = syntaxHighlighting(HighlightStyle.define([
  {tag:tags.keyword,color:"var(--accent)"},
  {tag:[tags.string,tags.regexp],color:"var(--success)"},
  {tag:[tags.number,tags.bool,tags.null],color:"var(--warning)"},
  {tag:tags.comment,color:"var(--muted)"},
  {tag:[tags.typeName,tags.className],color:"var(--info)"},
]));

export default function SourceEditor({code,path,language,startLine}: {
  code:string;path:string;language:string;startLine:number;
}) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let disposed = false;
    let editor:EditorView | null = null;
    async function mount() {
      let languageSupport:Extension = [];
      try {languageSupport = await languageExtension(language,path);} catch { /* Plain source remains readable. */ }
      if (disposed || !host.current) return;
      editor = new EditorView({
        parent:host.current,
        state:EditorState.create({
          doc:code,
          extensions:[
            EditorState.readOnly.of(true),EditorView.editable.of(false),
            EditorView.contentAttributes.of({"aria-label":`Source of ${path}`,"aria-readonly":"true",tabindex:"0"}),
            lineNumbers({formatNumber:line => String(line+startLine-1)}),highlightActiveLineGutter(),
            keymap.of(searchKeymap),search({top:true}),theme,highlighting,languageSupport,
          ],
        }),
      });
    }
    void mount();
    return () => {disposed=true;editor?.destroy();};
  },[code,path,language,startLine]);
  return <div ref={host}/>;
}
