"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { GraphNode, GraphEdge } from "@/lib/api/types";
import { Button, Notice } from "@/components/ui/primitives";
import { cityDistrictPositions } from "@/lib/city-districts";

export type SceneMode = "city" | "network" | "architecture" | "flow" | "impact" | "changes";

export default function ProjectScene({ nodes, edges, selected, onSelect, mode }: {
  nodes: GraphNode[]; edges: GraphEdge[]; selected: string | null; onSelect: (id: string) => void; mode: SceneMode;
}) {
  const host = useRef<HTMLDivElement>(null);
  const pick = useRef(onSelect);
  const selection = useRef(selected);
  const control = useRef<{reset: () => void; focus: () => void; highlight: (id: string|null) => void} | null>(null);
  const [failure, setFailure] = useState(false);
  const [fullscreenWarning,setFullscreenWarning]=useState(false);
  const [hovered, setHovered] = useState("");
  const [capacity,setCapacity]=useState(600);
  const sceneNodes=useMemo(() => {
    const city=mode === "city" || mode === "changes";
    const eligible=nodes.filter(n => city ? n.kind === "file" : mode === "architecture"
      ? ["component","endpoint","table","dependency"].includes(n.kind) : true);
    return {total:eligible.length,visible:[...eligible].sort((a,b) => (a.path ?? a.kind).localeCompare(b.path ?? b.kind) || a.id.localeCompare(b.id)).slice(0,capacity)};
  },[nodes,mode,capacity]);
  const visible=sceneNodes.visible;
  const selectionVisible=Boolean(selected && visible.some(n => n.id === selected));
  useEffect(() => { pick.current = onSelect; }, [onSelect]);
  useEffect(() => {selection.current=selected;control.current?.highlight(selected);}, [selected]);
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({antialias:false,alpha:false,powerPreference:"low-power"});
    } catch {
      queueMicrotask(() => setFailure(true));
      return;
    }
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#0b1017");
    const camera = new THREE.PerspectiveCamera(45,1,.1,5000);
    camera.position.set(35,45,55);
    const controls = new OrbitControls(camera,renderer.domElement);
    controls.enableDamping = false;
    controls.minDistance = 2;
    controls.maxDistance = 800;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.5));
    element.append(renderer.domElement);
    renderer.domElement.setAttribute("aria-label","Interactive project architecture scene. Use the graph or node table for keyboard selection.");
    const degree = new Map<string,number>();
    for (const edge of edges) {
      degree.set(edge.source,(degree.get(edge.source) ?? 0)+1);
      degree.set(edge.target,(degree.get(edge.target) ?? 0)+1);
    }
    const city = mode === "city" || mode === "changes";
    const districtPositions=city ? cityDistrictPositions(visible) : null;
    const groups = [...new Set(visible.map(n => city ? (n.path?.split("/").slice(0,-1).join("/") || "/") : n.kind))];
    const geometry = new THREE.BoxGeometry(1,1,1);
    const material = new THREE.MeshBasicMaterial();
    const mesh = new THREE.InstancedMesh(geometry,material,visible.length);
    const transform = new THREE.Object3D();
    const positions = new Map<string,THREE.Vector3>();
    const colors: THREE.Color[] = [];
    const groupCounts = new Map<string,number>();
    const groupWidth = Math.max(1,Math.ceil(Math.sqrt(visible.length / Math.max(1,groups.length))));
    for (const [index,node] of visible.entries()) {
      const group = city ? (node.path?.split("/").slice(0,-1).join("/") || "/") : node.kind;
      const groupIndex = groups.indexOf(group);
      const local = groupCounts.get(group) ?? 0;
      groupCounts.set(group,local+1);
      const angle = index * Math.PI * (3-Math.sqrt(5));
      const radius = 3+Math.sqrt(index)*1.7;
      const height = mode === "city" && typeof node.attrs.size === "number" ? 1+Math.log2(1+Math.max(0,node.attrs.size))/3 : 1;
      const position = mode === "network" || mode === "impact"
        ? new THREE.Vector3(Math.cos(angle)*radius,Math.sin(index*.9)*Math.sqrt(index),Math.sin(angle)*radius)
        : city
          ? new THREE.Vector3(districtPositions!.get(node.id)!.x,height/2,districtPositions!.get(node.id)!.z)
          : new THREE.Vector3(groupIndex*(groupWidth+3)*2+(local%groupWidth)*1.6,height/2,Math.floor(local/groupWidth)*1.6);
      positions.set(node.id,position);
      transform.position.copy(position);
      transform.scale.set(1,height,1);
      transform.updateMatrix();
      mesh.setMatrixAt(index,transform.matrix);
      const color = mode === "changes" ? node.attrs.change === "added" ? "#58c99a" : node.attrs.change === "removed" ? "#ff7775" : "#67a6ff" : mode === "impact"
        ? Number(node.attrs.findings_count) > 0 ? "#ff7775" : new THREE.Color().setHSL(.55,.65,.35+Math.min(.3,(degree.get(node.id) ?? 0)/40))
        : new THREE.Color().setHSL(.48+(groupIndex%5)*.035,.55,.55);
      colors.push(new THREE.Color(color));
      mesh.setColorAt(index,node.id === selection.current ? new THREE.Color("#e9b95f") : colors[index]!);
    }
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    const visibleIndex = new Map(visible.map((node, index) => [node.id, index]));
    const selectionColor = new THREE.Color("#e9b95f");
    let highlighted = selection.current ? visibleIndex.get(selection.current) : undefined;
    scene.add(mesh);
    const allowed = mode === "flow" ? new Set(["CALLS","EXPOSES","READS_FROM","WRITES_TO"]) : null;
    const points: THREE.Vector3[] = [];
    for (const edge of edges.slice(0,4000)) {
      const from = positions.get(edge.source), to = positions.get(edge.target);
      if (from && to && (!allowed || allowed.has(edge.kind))) points.push(from,to);
    }
    const edgeGeometry = new THREE.BufferGeometry().setFromPoints(points);
    const edgeMaterial = new THREE.LineBasicMaterial({color:"#496479",transparent:true,opacity:.55});
    scene.add(new THREE.LineSegments(edgeGeometry,edgeMaterial));
    const bounds = new THREE.Box3().setFromObject(mesh);
    const center = bounds.getCenter(new THREE.Vector3());
    const distance = Math.max(15,bounds.getBoundingSphere(new THREE.Sphere()).radius*2.8);
    controls.target.copy(center);
    camera.position.copy(center).add(new THREE.Vector3(.55,.7,.85).normalize().multiplyScalar(distance));
    controls.update();
    controls.saveState();
    function render() { renderer.render(scene,camera); }
    let animationFrame=0;
    const stopAnimation=() => {if(animationFrame) cancelAnimationFrame(animationFrame);animationFrame=0;};
    const initialCamera=camera.position.clone(), initialTarget=controls.target.clone();
    function moveCamera(position:THREE.Vector3,target:THREE.Vector3) {
      stopAnimation();
      if(window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        camera.position.copy(position);controls.target.copy(target);controls.update();render();return;
      }
      const fromPosition=camera.position.clone(), fromTarget=controls.target.clone(), started=performance.now();
      const frame=(time:number) => {
        const progress=Math.min(1,(time-started)/300), eased=1-Math.pow(1-progress,3);
        camera.position.lerpVectors(fromPosition,position,eased);controls.target.lerpVectors(fromTarget,target,eased);
        if (!controls.update()) render();
        animationFrame=progress < 1 ? requestAnimationFrame(frame) : 0;
      };
      animationFrame=requestAnimationFrame(frame);
    }
    controls.addEventListener("change",render);
    controls.addEventListener("start",stopAnimation);
    const observer = new ResizeObserver(() => {
      const width=Math.max(1,element!.clientWidth),height=Math.max(1,element!.clientHeight);
      camera.aspect = width/height;
      camera.updateProjectionMatrix();
      renderer.setSize(width,height);
      render();
    });
    observer.observe(element);
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let down = {x:0,y:0};
    function hit(event: PointerEvent) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.set((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1);
      raycaster.setFromCamera(pointer,camera);
      return visible[raycaster.intersectObject(mesh)[0]?.instanceId ?? -1];
    }
    const pointerDown = (e: PointerEvent) => {down={x:e.clientX,y:e.clientY};};
    const pointerUp = (e: PointerEvent) => {
      if (Math.hypot(e.clientX-down.x,e.clientY-down.y) < 4) {
        const node = hit(e);
        if (node) pick.current(node.id);
      }
    };
    let hoverFrame = 0;
    let hoverEvent: PointerEvent | undefined;
    const clearHover = () => {
      cancelAnimationFrame(hoverFrame);
      hoverFrame = 0;
      hoverEvent = undefined;
      setHovered("");
    };
    const pointerMove = (event: PointerEvent) => {
      if (event.buttons || event.pointerType === "touch") return;
      hoverEvent = event;
      if (hoverFrame) return;
      hoverFrame = requestAnimationFrame(() => {
        hoverFrame = 0;
        const node = hoverEvent ? hit(hoverEvent) : undefined;
        setHovered(node?.path ?? node?.name ?? "");
      });
    };
    const contextLost = (e: Event) => {e.preventDefault();setFailure(true);};
    renderer.domElement.addEventListener("pointerdown",pointerDown);
    renderer.domElement.addEventListener("pointerup",pointerUp);
    renderer.domElement.addEventListener("pointermove",pointerMove);
    renderer.domElement.addEventListener("pointerleave",clearHover);
    renderer.domElement.addEventListener("webglcontextlost",contextLost);
    control.current = {
      reset:() => moveCamera(initialCamera,initialTarget),
      highlight:(id) => {
        const next = id ? visibleIndex.get(id) : undefined;
        if (next === highlighted) return;
        if (highlighted !== undefined) mesh.setColorAt(highlighted, colors[highlighted]!);
        if (next !== undefined) mesh.setColorAt(next, selectionColor);
        highlighted = next;
        if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
        render();
      },
      focus:() => {
        const target = selection.current ? positions.get(selection.current) : undefined;
        if (target) moveCamera(target.clone().add(new THREE.Vector3(8,10,12)),target);
      },
    };
    render();
    return () => {
      control.current = null;
      stopAnimation();
      cancelAnimationFrame(hoverFrame);
      observer.disconnect();
      controls.dispose();
      renderer.domElement.removeEventListener("pointerdown",pointerDown);
      renderer.domElement.removeEventListener("pointerup",pointerUp);
      renderer.domElement.removeEventListener("pointermove",pointerMove);
      renderer.domElement.removeEventListener("pointerleave",clearHover);
      renderer.domElement.removeEventListener("webglcontextlost",contextLost);
      mesh.dispose();geometry.dispose();material.dispose();edgeGeometry.dispose();edgeMaterial.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [visible,edges,mode]);
  return <div className="space-y-2">
    <div className="flex flex-wrap gap-2">
      <label className="flex items-center gap-2 text-xs">3D detail limit<select className="rounded border border-border bg-surface px-2 py-1 text-fg" value={capacity} onChange={event => setCapacity(Number(event.target.value))}><option value={150}>150 nodes</option><option value={300}>300 nodes</option><option value={600}>600 nodes</option></select></label>
      <Button size="sm" onClick={() => control.current?.reset()}>Reset camera</Button>
      <Button size="sm" disabled={!selectionVisible} onClick={() => control.current?.focus()}>Focus selection</Button>
      <Button size="sm" onClick={() => {
        const element = host.current;
        setFullscreenWarning(false);
        if (element?.requestFullscreen) void element.requestFullscreen().catch(() => setFullscreenWarning(true));
        else setFullscreenWarning(true);
      }}>Fullscreen</Button>
    </div>
    {failure && <Notice tone="warning">Graphics are unavailable. Use the graph or node table to continue exploring.</Notice>}
    {fullscreenWarning && <Notice tone="info">Fullscreen could not open. You can continue exploring in this view.</Notice>}
    <div ref={host} className="bs-project-scene h-[420px] overflow-hidden rounded-xl border border-border bg-code"/>
    <p role="status" className="min-h-5 text-xs text-muted">{hovered || "Drag to orbit. Scroll to zoom. Right-drag to pan."}</p>
    <p className="text-xs text-muted">Displaying {visible.length} of {sceneNodes.total} eligible nodes. {selected && !selectionVisible && "The selected node is outside this 3D view. Inspect it in the node table or change the filters."}</p>
    <p className="text-xs text-muted">Up to {capacity} nodes and 4,000 input relationships. Gold indicates selection. {mode === "changes" ? "Green files were added, red removed, and blue modified. Heights carry no metric in this view." : mode === "city" ? "Height shows file bytes on a logarithmic scale. Files are grouped by directory." : mode === "impact" ? "Red indicates loaded static findings. Brighter blue indicates more connections. These are review indicators and concentration estimates." : "Colours group node kinds."} {mode === "flow" && "Connections show static extracted calls and data access."}</p>
  </div>;
}
