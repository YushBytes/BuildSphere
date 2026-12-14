"use client";

import { Maximize2, Minus, Plus, Scan } from "lucide-react";
import { useEffect, useRef } from "react";

import type { Layout, Quality } from "@/lib/observatory/scene";

import { mountObservatory, type ObservatoryRenderer, type SceneMetrics } from "./renderer";
import styles from "./observatory.module.css";

export default function ObservatoryCanvas({ layout, selected, quality, pick, hover, fault, measure, overviewOnResize = false, focusCue, focusMotion = true, relationshipId }: {
  layout: Layout; selected: string; quality: Quality; overviewOnResize?: boolean; focusCue?: string | null; focusMotion?: boolean; relationshipId?: string;
  pick(id: string): void; hover(id: string): void; fault(): void; measure(metrics: SceneMetrics): void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const labels = useRef<HTMLDivElement>(null);
  const renderer = useRef<ObservatoryRenderer>(null);
  const callbacks = useRef({ pick, hover, fault, measure });
  const selection = useRef(selected);
  const geometryKey = JSON.stringify([
    layout.nodes.map(node => [node.id, node.shape, node.label, node.group, node.x, node.z, node.y, node.findings]),
    layout.edges.map(edge => [edge.id, edge.from, edge.to, edge.provenance]),
  ]);
  const geometry = useRef({ key: "", renderer: null as ObservatoryRenderer | null });
  const focusNodePresent = layout.nodes.some(node => node.id === selected);

  useEffect(() => {
    callbacks.current = { pick, hover, fault, measure };
  }, [pick, hover, fault, measure]);
  useEffect(() => {
    selection.current = selected;
  }, [selected]);

  useEffect(() => {
    const container = host.current;
    const captionLayer = labels.current;
    if (!container || !captionLayer) return;
    let current: ObservatoryRenderer;
    try {
      current = mountObservatory(container, captionLayer, quality, {
        frameOverviewOnResize: overviewOnResize,
        pick: id => callbacks.current.pick(id), fault: () => callbacks.current.fault(),
        hover: id => callbacks.current.hover(id),
        measure: metrics => callbacks.current.measure(metrics),
      });
    } catch {
      callbacks.current.fault();
      return;
    }
    renderer.current = current;
    return () => {
      renderer.current = null;
      current.dispose();
    };
  }, [quality, overviewOnResize]);

  useEffect(() => {
    const current = renderer.current;
    if (!current) return;
    if (geometry.current.key !== geometryKey || geometry.current.renderer !== current) {
      current.replace(layout, selection.current);
      geometry.current = { key: geometryKey, renderer: current };
    }
  }, [layout, geometryKey, quality, overviewOnResize]);
  useEffect(() => {
    renderer.current?.select(selected, relationshipId);
  }, [selected, relationshipId, geometryKey, quality, overviewOnResize]);
  useEffect(() => {
    if (!focusCue || !focusNodePresent) return;
    let active = true;
    renderer.current?.frame(selected, () => {
      if (active) window.dispatchEvent(new CustomEvent("buildsphere:guide-camera-settled", {detail:{node:selected,cue:focusCue,at:performance.now()}}));
    }, !focusMotion);
    return () => {active = false;};
  }, [focusCue, focusMotion, selected, geometryKey, focusNodePresent, quality, overviewOnResize]);

  return (
    <div className={styles.stage}>
      <div ref={host} className={styles.canvas} data-testid="observatory-canvas" />
      <div ref={labels} className={styles.labels} aria-hidden="true" />
      <div className={styles.camera} role="group" aria-label="Camera">
        <button type="button" aria-label="Frame entire scene" title="Frame entire scene" onClick={() => renderer.current?.frame()}><Maximize2 size={17} aria-hidden /></button>
        <button type="button" aria-label="Focus selected entity" title="Focus selected entity" onClick={() => renderer.current?.frame(selected)}><Scan size={17} aria-hidden /></button>
        <button type="button" aria-label="Zoom in" title="Zoom in" onClick={() => renderer.current?.zoom(.78)}><Plus size={17} aria-hidden /></button>
        <button type="button" aria-label="Zoom out" title="Zoom out" onClick={() => renderer.current?.zoom(1.28)}><Minus size={17} aria-hidden /></button>
      </div>
    </div>
  );
}
