"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import * as THREE from "three";
import type { AudioSignal, AudioSignalStore } from "@/lib/voice/audio";

const vertex = `
uniform float energy; uniform float audioTime; uniform float motion;
varying vec3 vNormal; varying vec3 vPosition;
void main() {
  float ripple = sin(position.y * 4.0 + audioTime * 4.0) * sin(position.x * 3.0 - audioTime * 2.0);
  vec3 p = position * (1.0 + ripple * min(energy * 0.8, 0.075) * motion);
  vNormal = normalize(normalMatrix * normal);
  vPosition = (modelViewMatrix * vec4(p, 1.0)).xyz;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
}`;
const fragment = `
uniform vec3 tint; uniform float energy;
varying vec3 vNormal; varying vec3 vPosition;
void main() {
  vec3 n = normalize(vNormal); vec3 view = normalize(-vPosition);
  float rim = pow(1.0 - max(dot(n, view), 0.0), 2.6);
  float light = max(dot(n, normalize(vec3(-0.6, 0.9, 1.2))), 0.0);
  float glint = pow(max(dot(reflect(-normalize(vec3(-0.5,0.8,1.0)),n),view),0.0),36.0);
  vec3 body = tint * (0.15 + light * 0.47) + rim * tint * 0.75;
  body += vec3(0.92,1.0,0.97) * glint * 0.75 + tint * min(energy * 0.8,0.2);
  gl_FragColor = vec4(body, 1.0);
}`;

export default function AudioLens({ store, phase, motion }: { store: AudioSignalStore; phase: string; motion: boolean }) {
  const signal = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return <VoiceOrb signal={signal} phase={phase} motion={motion} />;
}

function VoiceOrb({ signal, phase, motion }: { signal: AudioSignal; phase: string; motion: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const draw = useRef<((signal: AudioSignal, phase: string, motion: boolean) => void) | null>(null);
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" }); }
    catch { element.dataset.renderer = "unavailable"; element.textContent = "Audio visualization unavailable"; return () => { element.textContent = ""; }; }
    const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(38, 1, 0.1, 20);
    camera.position.z = 3.6;
    const geometry = new THREE.SphereGeometry(1, 64, 48);
    const color = (token: string) => getComputedStyle(element).getPropertyValue(token).trim();
    let palette = { listening:color("--accent"), speaking:color("--info"), error:color("--danger"), ready:color("--muted") };
    const uniforms = { energy: { value: 0 }, audioTime: { value: 0 }, motion: { value: 1 }, tint: { value: new THREE.Color(palette.ready) } };
    const material = new THREE.ShaderMaterial({ vertexShader: vertex, fragmentShader: fragment, uniforms });
    scene.add(new THREE.Mesh(geometry, material));
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    renderer.setClearColor(0x000000, 0);
    element.append(renderer.domElement);
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let last: AudioSignal = { rms: 0, time: 0 }, state = "ready", animated = true, visible = true, lost = false;
    let fallback: HTMLSpanElement | undefined;
    const render = (value = last, nextPhase = state, animate = animated) => {
      last = value; state = nextPhase; animated = animate;
      if (!visible || lost) return;
      uniforms.energy.value = reduced.matches || !animated ? 0 : value.rms;
      uniforms.audioTime.value = reduced.matches || !animated ? 0 : value.time;
      uniforms.motion.value = reduced.matches || !animated ? 0 : 1;
      uniforms.tint.value.set(nextPhase === "listening" ? palette.listening : nextPhase === "speaking" ? palette.speaking : nextPhase === "error" ? palette.error : palette.ready);
      renderer.render(scene, camera);
      element.dataset.rms = String(value.rms);
      element.dataset.audioTime = String(value.time);
      element.dataset.drawCalls = String(renderer.info.render.calls);
    };
    draw.current = render;
    const contextLost = (event: Event) => {
      event.preventDefault(); lost = true;
      element.dataset.renderer = "unavailable"; element.dataset.drawCalls = "0";
      renderer.domElement.hidden = true;
      fallback = document.createElement("span"); fallback.textContent = "Audio visualization unavailable. Voice and text controls remain available.";
      element.append(fallback);
    };
    const contextRestored = () => {
      lost = false; fallback?.remove(); fallback = undefined;
      renderer.domElement.hidden = false; element.dataset.renderer = "threejs"; render();
    };
    renderer.domElement.addEventListener("webglcontextlost",contextLost);
    renderer.domElement.addEventListener("webglcontextrestored",contextRestored);
    const resize = () => { const size = Math.max(1, element.clientWidth); renderer.setSize(size, size); render(); };
    const observer = new ResizeObserver(resize); observer.observe(element);
    const intersection = new IntersectionObserver(entries => { visible = entries.some(entry => entry.isIntersecting); if (visible) render(); });
    intersection.observe(element);
    const theme = new MutationObserver(() => {
      palette = {listening:color("--accent"),speaking:color("--info"),error:color("--danger"),ready:color("--muted")}; render();
    });
    theme.observe(document.documentElement,{attributes:true,attributeFilter:["class","data-theme"]});
    reduced.addEventListener("change", resize);
    resize();
    return () => {
      draw.current = null; observer.disconnect(); intersection.disconnect(); theme.disconnect(); reduced.removeEventListener("change", resize);
      renderer.domElement.removeEventListener("webglcontextlost",contextLost); renderer.domElement.removeEventListener("webglcontextrestored",contextRestored); fallback?.remove();
      geometry.dispose(); material.dispose(); renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove();
    };
  }, []);
  useEffect(() => { draw.current?.(signal, phase, motion); }, [signal, phase, motion]);
  return <div ref={host} aria-hidden="true" data-voice-orb data-renderer="threejs" />;
}
