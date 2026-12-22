import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

import { frameDistance, relationshipStyle, type Layout, type PositionedNode, profiles, type Quality, type Shape, vocabulary } from "@/lib/observatory/scene";

export interface SceneMetrics { frameMs: number; calls: number; triangles: number; pixelRatio: number }
export interface ObservatoryRenderer {
  replace(layout: Layout, selected: string): void;
  select(id: string, relationshipId?: string): void;
  frame(id?: string, onSettled?: () => void, immediate?: boolean): void;
  zoom(factor: number): void;
  dispose(): void;
}

const amber = new THREE.Color("#ffce89");

const position = (node: PositionedNode) => new THREE.Vector3(node.x, (node.y ?? 0) + vocabulary[node.shape].height * .5, node.z);

function geometry(shape: Shape, quality: Quality) {
  if (shape === "endpoint") return new THREE.OctahedronGeometry(.78);
  if (shape === "data") return new THREE.CylinderGeometry(.7, .7, .8, quality === "cinematic" ? 16 : 12);
  if (shape === "dependency") return new THREE.TorusGeometry(.55, .16, 6, 12);
  if (shape === "symbol") return new THREE.CylinderGeometry(.48, .62, 1.25, 6);
  const dimensions = shape === "source" ? [.28, 2.2, 1.25] as const
    : shape === "structure" ? [1.45, .44, 1.3] as const : [.66, .73, .66] as const;
  return quality === "cinematic" ? new RoundedBoxGeometry(...dimensions, 1, .065) : new THREE.BoxGeometry(...dimensions);
}

const floorVertex = `
varying vec2 ground;
void main() {
  ground = position.xy;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const floorFragment = `
varying vec2 ground;
void main() {
  float dist = length(ground);
  float phase = abs(fract(dist / 5.5 - 0.5) - 0.5);
  float ring = 1.0 - smoothstep(0.009, 0.009 + fwidth(dist) / 5.5, phase);
  float horizon = exp(-dist * 0.022);
  vec3 ink = vec3(0.035, 0.062, 0.063) + vec3(0.03, 0.04, 0.039) * horizon;
  gl_FragColor = vec4(ink + vec3(0.07, 0.11, 0.20) * ring * horizon * 0.2, 1.0);
}`;

export function mountObservatory(
  host: HTMLElement, labels: HTMLElement, quality: Quality,
  events: { pick(id: string): void; hover(id: string): void; fault(): void; measure(metrics: SceneMetrics): void; frameOverviewOnResize?: boolean },
): ObservatoryRenderer {
  const renderer = new THREE.WebGLRenderer({ antialias: quality === "cinematic", powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, profiles[quality].dpr));
  renderer.setClearColor("#131a2b");
  renderer.setSize(1, 1);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.34;
  const canvas = renderer.domElement;
  canvas.setAttribute("aria-hidden", "true");
  host.append(canvas);
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 1000);
  camera.position.set(12, 14, 18);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = false;
  controls.minDistance = 3;
  controls.maxDistance = 280;
  controls.maxPolarAngle = Math.PI * .48;
  const world = new THREE.Scene();
  world.fog = new THREE.FogExp2("#131a2b", .005);
  world.add(new THREE.HemisphereLight("#d7e5ff", "#1c253b", 1.1));
  const key = new THREE.DirectionalLight("#fff0d7", 3.2);
  key.position.set(-6, 12, 3);
  world.add(key);
  const rim = new THREE.DirectionalLight("#9fb7ef", quality === "cinematic" ? 2.7 : 1.0);
  rim.position.set(5, 3, -7);
  world.add(rim);
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(1500, 1500),
    new THREE.ShaderMaterial({ vertexShader: floorVertex, fragmentShader: floorFragment }),
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -.34;
  world.add(floor);

  const layer = new THREE.Group();
  world.add(layer);
  const materials = new Set<THREE.Material>();
  const geometries = new Set<THREE.BufferGeometry>();
  const instances: { mesh: THREE.InstancedMesh; nodes: PositionedNode[] }[] = [];
  const positions = new Map<string, PositionedNode>();
  const ray = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  let down: { x: number; y: number; id: number } | undefined;
  let size: Layout | undefined;
  let drawn = "";
  let drawnRelationship = "";
  let disposed = false;
  let lost = false;
  let requested = 0;
  let transition = 0;
  let highlight: THREE.LineSegments | undefined;
  let selectedPaths: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial> | undefined;
  const captions: { element: HTMLElement; anchor: THREE.Vector3 }[] = [];
  const captionWidths = new WeakMap<HTMLElement, { text: string | null; width: number; available: number }>();
  const selectionLabel = document.createElement("span");
  const projection = new THREE.Vector3();
  labels.append(selectionLabel);

  function placeCaption(element: HTMLElement, anchor: THREE.Vector3) {
    projection.copy(anchor).project(camera);
    const x = (projection.x + 1) * .5;
    const y = (1 - projection.y) * .5;
    element.hidden = !Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(projection.z)
      || projection.z < -1 || projection.z > 1 || x < .08 || x > .92 || y < .08 || y > .91;
    if (!element.hidden) {
      const available = host.clientWidth;
      let measured = captionWidths.get(element);
      if (!measured || measured.text !== element.textContent || measured.available !== available) {
        measured = { text: element.textContent, width: element.offsetWidth, available };
        captionWidths.set(element, measured);
      }
      const margin = Math.min(measured.width * .5 + 8, available * .5);
      const clamped = Math.max(margin, Math.min(available - margin, x * available));
      const left = `${(clamped / Math.max(available, 1) * 100).toFixed(2)}%`;
      const top = `${(y * 100).toFixed(2)}%`;
      if (element.style.left !== left) element.style.left = left;
      if (element.style.top !== top) element.style.top = top;
    }
  }

  function render() {
    requested = 0;
    if (lost || disposed || document.hidden) return;
    const start = performance.now();
    try {
      renderer.render(world, camera);
    } catch {
      lost = true;
      events.fault();
      return;
    }
    for (const { element, anchor } of captions) placeCaption(element, anchor);
    const selected = positions.get(drawn);
    selectionLabel.hidden = !selected;
    if (selected) placeCaption(selectionLabel, position(selected).add(new THREE.Vector3(0, 1.1, 0)));
    const metrics = {
      frameMs: performance.now() - start, calls: renderer.info.render.calls,
      triangles: renderer.info.render.triangles, pixelRatio: renderer.getPixelRatio(),
    };
    host.dataset.drawCalls = String(metrics.calls);
    host.dataset.cpuRenderMs = String(metrics.frameMs);
    host.dataset.drawnNodes = String(positions.size);
    host.dataset.frustumNodes = String([...positions.values()].filter(node => {
      const projected = position(node).project(camera);
      return Number.isFinite(projected.x) && Number.isFinite(projected.y) && Number.isFinite(projected.z)
        && Math.abs(projected.x) <= 1 && Math.abs(projected.y) <= 1 && Math.abs(projected.z) <= 1;
    }).length);
    host.dataset.triangles = String(metrics.triangles);
    host.dataset.pixelRatio = String(metrics.pixelRatio);
    host.dataset.geometries = String(renderer.info.memory.geometries);
    host.dataset.textures = String(renderer.info.memory.textures);
    events.measure(metrics);
  }

  function redraw() {
    if (!lost && !disposed && !document.hidden && !requested) requested = requestAnimationFrame(render);
  }

  function stopMotion() {
    cancelAnimationFrame(transition);
    transition = 0;
  }

  function move(to: THREE.Vector3, target: THREE.Vector3, onSettled?: () => void) {
    stopMotion();
    const priorPose = [...camera.position.toArray(), ...controls.target.toArray()];
    if (reduce.matches || quality === "compatibility" || document.hidden || !priorPose.every(Number.isFinite)) {
      camera.position.copy(to);
      controls.target.copy(target);
      controls.update();
      redraw();
      if (onSettled) requestAnimationFrame(onSettled);
      return;
    }
    const start = performance.now();
    const from = camera.position.clone();
    const aim = controls.target.clone();
    function tick(now: number) {
      const t = 1 - Math.pow(1 - Math.min((now - start) / 320, 1), 3);
      camera.position.lerpVectors(from, to, t);
      controls.target.lerpVectors(aim, target, t);
      controls.update();
      redraw();
      transition = t < 1 ? requestAnimationFrame(tick) : 0;
      if (t === 1 && onSettled) requestAnimationFrame(onSettled);
    }
    transition = requestAnimationFrame(tick);
  }

  function frame(id?: string, immediate = false, onSettled?: () => void) {
    stopMotion();
    const node = id ? positions.get(id) : undefined;
    const target = node ? position(node) : new THREE.Vector3();
    const bounds = new THREE.Box3();
    for (const district of size?.districts ?? []) {
      bounds.expandByPoint(new THREE.Vector3(district.x-district.width/2, district.y ?? 0, district.z-district.depth/2));
      bounds.expandByPoint(new THREE.Vector3(district.x+district.width/2, (district.y ?? 0) + 3, district.z+district.depth/2));
    }
    // A loading/empty scope has no district bounds. Feeding +/-Infinity through
    // the corner-framing calculation poisons OrbitControls before data arrives.
    if (bounds.isEmpty()) bounds.set(new THREE.Vector3(-4, 0, -4), new THREE.Vector3(4, 3, 4));
    const sphere = bounds.isEmpty() ? new THREE.Sphere(new THREE.Vector3(), 5) : bounds.getBoundingSphere(new THREE.Sphere());
    if (!node) target.copy(sphere.center);
    let radius = frameDistance(1.7, camera.aspect, camera.fov);
    if (!node) {
      const direction = new THREE.Vector3(.42,.7,.8).normalize();
      const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0,1,0),direction).normalize();
      const up = new THREE.Vector3().crossVectors(direction,right);
      const tanV = Math.tan(camera.fov*Math.PI/360);
      radius = 0;
      for (const x of [bounds.min.x,bounds.max.x]) for (const y of [bounds.min.y,bounds.max.y])
        for (const z of [bounds.min.z,bounds.max.z]) {
          const relative = new THREE.Vector3(x,y,z).sub(target);
          radius = Math.max(radius,relative.dot(direction)+Math.max(
            Math.abs(relative.dot(right))/(tanV*camera.aspect),Math.abs(relative.dot(up))/tanV));
        }
      radius = Math.max(6,radius*1.12);
    }
    const to = target.clone().add(new THREE.Vector3(.42, .7, .8).normalize().multiplyScalar(radius));
    if (immediate || (camera.position.distanceToSquared(to) < 1e-8 && controls.target.distanceToSquared(target) < 1e-8)) {
      camera.position.copy(to);
      controls.target.copy(target);
      controls.update();
      redraw();
      if (onSettled) requestAnimationFrame(onSettled);
    } else move(to, target, onSettled);
  }

  function edgePoints(only?: string, kind?: string, relationshipId?: string) {
    const points: THREE.Vector3[] = [];
    for (const edge of size?.edges ?? []) {
      if (relationshipId && edge.id !== relationshipId) continue;
      if (kind && edge.kind !== kind) continue;
      if (only && edge.from !== only && edge.to !== only) continue;
      const a = positions.get(edge.from), b = positions.get(edge.to);
      if (!a || !b || a === b) continue;
      const from = position(a), to = position(b);
      const mid = from.clone().lerp(to, .5);
      mid.y = Math.max(from.y, to.y) + Math.min(1.45, from.distanceTo(to) * .09);
      if (edge.provenance === "heuristic") {
        points.push(from, from.clone().lerp(mid, .65), mid, mid.clone().lerp(to, .65));
      } else points.push(from, mid, mid, to);
      if (only) {
        const mark = mid.clone().lerp(to, .74);
        const back = mid.clone().sub(to).normalize().multiplyScalar(.29);
        const side = new THREE.Vector3(-back.z, 0, back.x).normalize().multiplyScalar(.14);
        points.push(mark, mark.clone().add(back).add(side), mark, mark.clone().add(back).sub(side));
      }
    }
    return points;
  }

  function select(id: string, relationshipId = "") {
    if (drawn === id && drawnRelationship === relationshipId) return;
    const previous = drawn;
    drawn = id;
    drawnRelationship = relationshipId;
    host.dataset.selectedNode = positions.has(id) ? id : "";
    host.dataset.selectedRelationship = size?.edges.some(edge => edge.id === relationshipId) ? relationshipId : "";
    selectionLabel.textContent = positions.get(id)?.label ?? "";
    selectionLabel.dataset.selected = "true";
    for (const { mesh, nodes } of instances) {
      nodes.forEach((node, i) => {
        if (node.id === id || node.id === previous || !mesh.instanceColor) {
          mesh.setColorAt(i, node.id === id ? amber : new THREE.Color(node.findings ? "#e7a178" : vocabulary[node.shape].color));
        }
      });
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
    if (highlight) {
      highlight.geometry.dispose();
      highlight.geometry = new THREE.BufferGeometry().setFromPoints(edgePoints(id, undefined, relationshipId || undefined));
      highlight.visible = !!id;
    }
    if (selectedPaths) {
      selectedPaths.geometry.dispose();
      const tubes: THREE.BufferGeometry[] = [];
      for (const edge of size?.edges ?? []) {
        if (relationshipId && edge.id !== relationshipId) continue;
        if (tubes.length === 12) break;
        if ((edge.from !== id && edge.to !== id) || edge.provenance === "heuristic") continue;
        const source = positions.get(edge.from), target = positions.get(edge.to);
        if (!source || !target || source === target) continue;
        const a = position(source), b = position(target);
        const mid = a.clone().lerp(b, .5);
        mid.y = Math.max(a.y, b.y) + Math.min(1.45, a.distanceTo(b) * .09);
        const curve = new THREE.CatmullRomCurve3([a, mid, b]);
        tubes.push(new THREE.TubeGeometry(curve, 16, .037, 4, false));
      }
      selectedPaths.geometry = tubes.length ? mergeGeometries(tubes) : new THREE.BufferGeometry();
      for (const tube of tubes) tube.dispose();
      selectedPaths.visible = tubes.length > 0;
    }
    redraw();
  }

  function releaseLayer() {
    for (const { mesh } of instances) mesh.dispose();
    for (const item of materials) item.dispose();
    for (const item of geometries) item.dispose();
    highlight?.geometry.dispose();
    selectedPaths?.geometry.dispose();
    highlight = undefined;
    selectedPaths = undefined;
    materials.clear();
    geometries.clear();
    instances.length = 0;
    positions.clear();
    layer.clear();
    for (const { element } of captions) element.remove();
    captions.length = 0;
  }

  function replace(layout: Layout, selected: string) {
    stopMotion();
    const isFirst = !size;
    const resized = size && (size.width !== layout.width || size.depth !== layout.depth);
    releaseLayer();
    size = layout;
    for (const node of layout.nodes) positions.set(node.id, node);
    const transform = new THREE.Object3D();
    const slabs = new RoundedBoxGeometry(1, .28, 1, 1, .12);
    const slabMaterial = new THREE.MeshStandardMaterial({ color: "#51668b", roughness: .48, metalness: .32 });
    const platforms = new THREE.InstancedMesh(slabs, slabMaterial, layout.districts.length);
    layout.districts.forEach((group, index) => {
      transform.position.set(group.x, (group.y ?? 0) - .15, group.z);
      transform.scale.set(group.width, 1, group.depth);
      transform.updateMatrix();
      platforms.setMatrixAt(index, transform.matrix);
    });
    instances.push({ mesh: platforms, nodes: [] });
    geometries.add(slabs);
    materials.add(slabMaterial);
    layer.add(platforms);
    if (quality !== "compatibility") {
      const baseMaterial = new THREE.MeshStandardMaterial({color:"#253a36",roughness:.7,metalness:.2});
      const bases = new THREE.InstancedMesh(slabs,baseMaterial,layout.districts.length);
      layout.districts.forEach((group,index) => {
        transform.position.set(group.x,(group.y ?? 0)-.42,group.z);
        transform.scale.set(group.width+.45,1.1,group.depth+.45);
        transform.updateMatrix();
        bases.setMatrixAt(index,transform.matrix);
      });
      materials.add(baseMaterial);
      instances.push({mesh:bases,nodes:[]});
      layer.add(bases);
    }

    if (layout.districts.length <= 10) {
      for (const district of layout.districts) {
        const element = document.createElement("span");
        element.textContent = district.group;
        labels.prepend(element);
        captions.push({ element, anchor: new THREE.Vector3(district.x, (district.y ?? 0) - .1, district.z + district.depth * .5) });
      }
    }

    for (const category of Object.keys(vocabulary) as Shape[]) {
      const nodes = layout.nodes.filter(node => node.shape === category);
      if (!nodes.length) continue;
      const form = geometry(category, quality);
      const material = new THREE.MeshStandardMaterial({
        roughness: quality === "cinematic" ? .36 : .48, metalness: quality === "compatibility" ? .05 : .38,
      });
      const mesh = new THREE.InstancedMesh(form, material, nodes.length);
      transform.scale.setScalar(1);
      nodes.forEach((node, i) => {
        transform.position.copy(position(node));
        transform.updateMatrix();
        mesh.setMatrixAt(i, transform.matrix);
        mesh.setColorAt(i, new THREE.Color(node.findings ? "#e7a178" : vocabulary[node.shape].color));
      });
      geometries.add(form);
      materials.add(material);
      instances.push({ mesh, nodes });
      layer.add(mesh);
    }
    for (const kind of new Set(layout.edges.map(edge => edge.kind))) {
      const style = relationshipStyle(kind);
      const links = new THREE.BufferGeometry().setFromPoints(edgePoints(undefined, kind));
      const options = { color:style.color, transparent:true, opacity:kind === "CONTAINS" ? .25 : .7, toneMapped:false };
      const material = style.pattern === "solid" ? new THREE.LineBasicMaterial(options)
        : new THREE.LineDashedMaterial({...options,dashSize:style.pattern === "dotted" ? .06 : .35,gapSize:.18});
      const path = new THREE.LineSegments(links,material);
      path.computeLineDistances();
      geometries.add(links);
      materials.add(material);
      layer.add(path);
    }
    const selectedStyle = new THREE.LineBasicMaterial({ color: amber, transparent: true, opacity: .96, toneMapped: false });
    materials.add(selectedStyle);
    highlight = new THREE.LineSegments(new THREE.BufferGeometry(), selectedStyle);
    layer.add(highlight);
    if (quality !== "compatibility") {
      const pathMaterial = new THREE.MeshBasicMaterial({ color: amber, toneMapped: false });
      materials.add(pathMaterial);
      selectedPaths = new THREE.Mesh(new THREE.BufferGeometry(), pathMaterial);
      layer.add(selectedPaths);
    }
    drawn = "";
    select(selected);
    if (isFirst || resized) frame(undefined, isFirst);
    redraw();
  }

  function pointerDown(event: PointerEvent) {
    if (event.button === 0) down = { x: event.clientX, y: event.clientY, id: event.pointerId };
  }
  function hitNode(event: PointerEvent) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return undefined;
    pointer.set((event.clientX - rect.left) / rect.width * 2 - 1, -(event.clientY - rect.top) / rect.height * 2 + 1);
    ray.setFromCamera(pointer, camera);
    const targets = instances.filter(entry => entry.nodes.length);
    const hit = ray.intersectObjects(targets.map(entry => entry.mesh), false)[0];
    return hit?.instanceId === undefined ? undefined
      : targets.find(entry => entry.mesh === hit.object)?.nodes[hit.instanceId];
  }
  function pointerUp(event: PointerEvent) {
    const start = down;
    down = undefined;
    if (!start || start.id !== event.pointerId || Math.hypot(event.clientX - start.x, event.clientY - start.y) > 5) return;
    const node = hitNode(event);
    if (node) {
      events.pick(node.id);
      frame(node.id);
    }
  }
  let lastHover = 0;
  function pointerMove(event: PointerEvent) {
    if (event.buttons || event.pointerType === "touch" || performance.now() - lastHover < 30) return;
    lastHover = performance.now();
    const node = hitNode(event);
    canvas.style.cursor = node ? "pointer" : "grab";
    events.hover(node?.id ?? "");
  }
  function pointerLeave() {
    down = undefined;
    events.hover("");
  }
  function contextLost(event: Event) {
    event.preventDefault();
    lost = true;
    stopMotion();
    events.fault();
  }
  function visibility() {
    if (document.hidden) stopMotion();
    else redraw();
  }
  function resize() {
    const width = Math.max(1, host.clientWidth), height = Math.max(1, host.clientHeight);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height);
    if (size) frame(events.frameOverviewOnResize ? undefined : drawn || undefined, true);
    redraw();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  resize();
  canvas.addEventListener("pointerdown", pointerDown);
  canvas.addEventListener("pointerup", pointerUp);
  canvas.addEventListener("pointermove", pointerMove);
  canvas.addEventListener("pointerleave", pointerLeave);
  canvas.addEventListener("pointercancel", pointerLeave);
  canvas.addEventListener("webglcontextlost", contextLost);
  controls.addEventListener("change", redraw);
  controls.addEventListener("start", stopMotion);
  document.addEventListener("visibilitychange", visibility);
  return {
    replace, select, frame: (id, onSettled, immediate = false) => frame(id, immediate, onSettled),
    zoom: factor => {
      const direction = camera.position.clone().sub(controls.target);
      const distance = THREE.MathUtils.clamp(direction.length() * factor, controls.minDistance, controls.maxDistance);
      move(controls.target.clone().add(direction.setLength(distance)), controls.target.clone());
    },
    dispose() {
      disposed = true;
      stopMotion();
      cancelAnimationFrame(requested);
      observer.disconnect();
      controls.dispose();
      canvas.removeEventListener("pointerdown", pointerDown);
      canvas.removeEventListener("pointerup", pointerUp);
      canvas.removeEventListener("pointermove", pointerMove);
      canvas.removeEventListener("pointerleave", pointerLeave);
      canvas.removeEventListener("pointercancel", pointerLeave);
      canvas.removeEventListener("webglcontextlost", contextLost);
      document.removeEventListener("visibilitychange", visibility);
      releaseLayer();
      floor.geometry.dispose();
      floor.material.dispose();
      selectionLabel.remove();
      renderer.dispose();
      if (!lost) renderer.forceContextLoss();
      canvas.remove();
    },
  };
}
