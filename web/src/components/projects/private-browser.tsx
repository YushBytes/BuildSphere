"use client";

import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { request } from "@/lib/api/client";

type Frame = {image: string; width: number; height: number};

export function PrivateBrowser({base, run, version, width, path}: {
  base: string; run: string; version: string; width: number; path: string;
}) {
  const [text, setText] = useState("");
  const screen = useRef<HTMLImageElement>(null);
  const action = useMutation({mutationFn: (command: Record<string, unknown>) => request<Frame>(`${base}/runs/${run}/browser`, {
    method: "POST", body: {version_id: version, width, path, ...command}, timeoutMs: 20_000,
  })});
  const execute = action.mutate;
  useEffect(() => { execute({action: "navigate"}); }, [execute, width, path]);
  return <div style={{width: "100%", maxWidth: width}}>
    <div style={{display: "flex", flexWrap: "wrap", gap: 6, paddingBottom: 10}}>
      <button disabled={action.isPending} onClick={() => execute({action: "view"})}>Refresh view</button>
      <button disabled={action.isPending} onClick={() => execute({action: "reload"})}>Reload application</button>
      <button disabled={action.isPending} onClick={() => execute({action: "key", key: "Tab"})}>Tab</button>
      <button disabled={action.isPending} onClick={() => execute({action: "key", key: "Enter"})}>Enter</button>
    </div>
    {action.error && <p role="alert">{action.error.message}</p>}
    {!action.data && <p role="status">{action.isPending ? "Opening isolated browser…" : "Refresh the application view to reconnect."}</p>}
    {action.data && <>
      {/* The sandbox returns bounded PNG pixels. Imported HTML and scripts never enter this document. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img ref={screen} src={`data:image/png;base64,${action.data.image}`} alt="Interactive application in the isolated browser"
        tabIndex={0} aria-busy={action.isPending} draggable={false} style={{display: "block", width: "100%", borderRadius: 8, cursor: "crosshair"}}
        onClick={event => {
          if (action.isPending || !screen.current) return;
          const rect = screen.current.getBoundingClientRect();
          execute({action: "click", x: (event.clientX - rect.left) * width / rect.width, y: (event.clientY - rect.top) * 720 / rect.height});
        }} onKeyDown={event => {
          if (event.key === "Escape") screen.current?.blur();
          if (event.key === "Enter") {
            event.preventDefault();
            if (!action.isPending) execute({action: "key", key: event.key});
          }
        }}/>
      <form onSubmit={event => {event.preventDefault(); execute({action: "type", text}); setText("");}}
        style={{display: "flex", flexWrap: "wrap", gap: 6, paddingTop: 10}}>
        <label>Type into focused application field<input value={text} maxLength={1000} onChange={event => setText(event.target.value)} autoComplete="off"/></label>
        <button disabled={action.isPending || !text}>Send text</button>
      </form>
    </>}
  </div>;
}
