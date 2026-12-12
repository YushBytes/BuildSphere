"use client";

import { Box, ListTree } from "lucide-react";
import dynamic from "next/dynamic";
import { useMemo, useRef, useState } from "react";

import { layoutScene, relationshipStyle, type Quality, type SemanticScene, type View, vocabulary } from "@/lib/observatory/scene";

import type { SceneMetrics } from "./renderer";
import styles from "./observatory.module.css";

const Canvas = dynamic(() => import("./canvas"), {
  ssr: false, loading: () => <div className={styles.stage} role="status">Preparing the 3D view...</div>,
});
const profiles: Quality[] = ["cinematic", "balanced", "compatibility"];

function initialQuality(): Quality {
  try {
    const choice = localStorage.getItem("buildsphere.observatory.quality");
    return profiles.find(item => item === choice) ?? "balanced";
  } catch {
    return "balanced";
  }
}

export function Observatory({ scene, selected, onSelect }: {
  scene: SemanticScene; selected: string; onSelect(id: string): void;
}) {
  const [quality, setQuality] = useState(initialQuality);
  const [view, setView] = useState<View>("overview");
  const [list, setList] = useState(false);
  const [failed, setFailed] = useState(false);
  const [recommendation, setRecommendation] = useState<Quality>();
  const [group, setGroup] = useState("");
  const [hovered, setHovered] = useState("");
  const [relationship, setRelationship] = useState("");
  const slow = useRef(0);
  const active = scene.nodes.find(node => node.id === selected);
  const district = active?.group === group ? group : "";
  const districtOptions = [...new Set(scene.nodes.map(node => node.group))].sort();
  const layout = useMemo(() => {
    const result = layoutScene(scene, selected, view, quality, district);
    return {...result, edges:result.edges.filter(edge => !relationship || edge.kind === relationship)};
  }, [scene, selected, view, quality, district, relationship]);
  const hoveredNode = layout.nodes.find(node => node.id === hovered);
  const shapes = [...new Set(layout.nodes.map(node => node.shape))];
  const groups = new Map<string, typeof scene.nodes>();
  for (const node of scene.nodes) groups.set(node.group, [...(groups.get(node.group) ?? []), node]);

  function measure(metrics: SceneMetrics) {
    slow.current = metrics.frameMs > 18 ? slow.current + 1 : 0;
    if (slow.current >= 6 && quality !== "compatibility") {
      setRecommendation(quality === "cinematic" ? "balanced" : "compatibility");
    }
  }
  function chooseQuality(choice: Quality) {
    setQuality(choice);
    setRecommendation(undefined);
    slow.current = 0;
    try { localStorage.setItem("buildsphere.observatory.quality", choice); } catch { /* storage is optional */ }
  }

  return (
    <div className={styles.observatory}>
      <div className={styles.toolbar}>
        <div role="group" aria-label="Scene level" className={styles.segment}>
          <button type="button" aria-pressed={view === "overview"} onClick={() => setView("overview")}>Overview</button>
          <button type="button" aria-pressed={view === "connections"} onClick={() => setView("connections")}>Connections</button>
        </div>
        {districtOptions.length > 1 && <label className={styles.profile}>District
          <select aria-label="District" value={district} onChange={event => {
            const next = event.target.value;
            const member = scene.nodes.find(node => node.group === next && node.source);
            setGroup(next);
            setView("overview");
            if (member) onSelect(member.id);
            else if (next) {
              const fallback = scene.nodes.find(node => node.group === next);
              if (fallback) onSelect(fallback.id);
            }
          }}>
            <option value="">All districts</option>
            {districtOptions.map(item => <option key={item}>{item}</option>)}
          </select>
        </label>}
        <label className={styles.profile}>Relationships
          <select aria-label="Relationship type" value={relationship} onChange={event => setRelationship(event.target.value)}>
            <option value="">All types</option>
            {[...new Set(scene.edges.map(edge => edge.kind))].sort().map(kind =>
              <option key={kind} value={kind}>{relationshipStyle(kind).label}</option>)}
          </select>
        </label>
        <label className={styles.profile}>Quality
          <select aria-label="Quality" value={quality} onChange={event => chooseQuality(event.target.value as Quality)}>
            <option value="balanced">Balanced</option><option value="cinematic">Cinematic</option>
            <option value="compatibility">Compatibility</option>
          </select>
        </label>
        <button type="button" className={styles.mode} aria-pressed={list || failed}
          onClick={() => {
            if (failed) { setFailed(false); setList(false); }
            else setList(value => !value);
          }}>
          {list || failed ? <Box size={16} aria-hidden /> : <ListTree size={16} aria-hidden />}
          {failed ? "Retry 3D" : list ? "Open 3D view" : "Use list view"}
        </button>
      </div>
      {recommendation && <p className={styles.notice} role="status">
        Rendering is taking longer on this device. <button type="button" onClick={() => chooseQuality(recommendation)}>
          Use {recommendation}</button>
      </p>}
      {failed && <p className={styles.notice} role="status">3D is unavailable. Explore the same source entities below.</p>}
      {list || failed ? (
        <div className={styles.flat} aria-label="Source entities by group">
          {[...groups].map(([name, nodes]) => <section key={name}>
            <h3>{name}</h3>
            <ul>{nodes.map(node => <li key={node.id}>
              <button type="button" aria-pressed={node.id === selected} onClick={() => onSelect(node.id)}>
                <span>{node.label}</span><small>{node.kind}</small>
              </button>
            </li>)}</ul>
          </section>)}
        </div>
      ) : <Canvas layout={layout} selected={selected} quality={quality} pick={onSelect}
        overviewOnResize={view === "overview"}
        hover={setHovered} fault={() => setFailed(true)} measure={measure} />}
      <div className={styles.marker}>
        {active && <div className={styles.selected}><span aria-hidden /> <strong>{active.label}</strong><small>{active.kind}</small></div>}
        <small>{layout.nodes.length} of {layout.total} loaded entities{scene.truncated ? ` · Excerpt of ${scene.totalNodes ?? "more"} stored entities` : ""}</small>
      </div>
      {hoveredNode && hoveredNode.id !== selected && !list && !failed &&
        <div className={styles.hover}>Under pointer · {hoveredNode.label} · {hoveredNode.kind}</div>}
      <ul aria-label="Scene legend" className={styles.legend}>
        {shapes.map(kind => <li key={kind}>
          <span className={styles[kind]} style={{ "--swatch": vocabulary[kind].color } as React.CSSProperties} aria-hidden />
          {vocabulary[kind].label}
        </li>)}
        {[...new Set(layout.edges.map(edge => edge.kind))].map(kind => {
          const style = relationshipStyle(kind);
          return <li key={kind}><span aria-hidden style={{background:"none",width:22,height:0,borderTop:`2px ${style.pattern} ${style.color}`}} />{style.label} ({style.pattern})</li>;
        })}
        {layout.edges.length > 0 && <li>Static source relationships</li>}
      </ul>
    </div>
  );
}
