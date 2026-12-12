"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import * as THREE from "three";
import { useMotionDisabled } from "@/components/ui";

interface PortDef {
  name: string;
  lat: number;
  lon: number;
  origin?: boolean;
}

const PORTS: readonly PortDef[] = [
  { name: "Nhava Sheva", lat: 18.95, lon: 72.95, origin: true },
  { name: "Jebel Ali", lat: 25.01, lon: 55.06 },
  { name: "Mombasa", lat: -4.04, lon: 39.67 },
];

const RADIUS = 1.35;

function latLonToVec3(latDeg: number, lonDeg: number, radius: number): THREE.Vector3 {
  const phi = ((90 - latDeg) * Math.PI) / 180;
  const theta = ((lonDeg + 180) * Math.PI) / 180;
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta)
  );
}

function buildArcPoints(from: THREE.Vector3, to: THREE.Vector3, radius: number, segments = 48): THREE.Vector3[] {
  const a = from.clone().normalize();
  const b = to.clone().normalize();
  const angle = a.angleTo(b);
  const sinAngle = Math.sin(angle);
  const points: THREE.Vector3[] = [];
  const heightBoost = 0.18 + angle * 0.22;

  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    let dir: THREE.Vector3;
    if (sinAngle < 1e-4) {
      dir = a.clone().lerp(b, t).normalize();
    } else {
      const wa = Math.sin((1 - t) * angle) / sinAngle;
      const wb = Math.sin(t * angle) / sinAngle;
      dir = a.clone().multiplyScalar(wa).addScaledVector(b, wb).normalize();
    }
    const lift = Math.sin(Math.PI * t) * heightBoost;
    points.push(dir.multiplyScalar(radius + lift));
  }
  return points;
}

function checkWebGL(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const testCanvas = document.createElement("canvas");
    return Boolean(testCanvas.getContext("webgl2") || testCanvas.getContext("webgl"));
  } catch {
    return false;
  }
}

const emptySubscribe = () => () => {};

function GlobeFallback() {
  return (
    <div className="globe-fallback" role="img" aria-label="Trade route globe: Nhava Sheva to Jebel Ali and Mombasa">
      <div className="globe-fallback-ring">
        <span className="globe-fallback-port globe-fallback-nhava">Nhava Sheva</span>
        <span className="globe-fallback-port globe-fallback-jebel">Jebel Ali</span>
        <span className="globe-fallback-port globe-fallback-mombasa">Mombasa</span>
      </div>
    </div>
  );
}

export default function LaunchGlobe() {
  const webglSupported = useSyncExternalStore(emptySubscribe, checkWebGL, () => true);
  const reduced = useMotionDisabled();
  const stageRef = useRef<HTMLDivElement>(null);
  const labelRefs = useRef<(HTMLSpanElement | null)[]>([]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage || !webglSupported) return;

    const isDark = document.documentElement.getAttribute("data-theme") !== "light";
    const cyanHex = isDark ? 0x22d3ee : 0x0891b2;
    const blueHex = isDark ? 0x3b82f6 : 0x2563eb;
    const amberHex = isDark ? 0xfbbf24 : 0xb45309;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);
    renderer.domElement.className = "globe-canvas";
    stage.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 20);
    camera.position.set(0, 0, 4.3);

    const globeGroup = new THREE.Group();
    globeGroup.rotation.order = "XYZ";
    scene.add(globeGroup);

    // Uniform Fibonacci dot sphere (no land mask data)
    const isMobile = window.innerWidth < 768;
    const dotCount = isMobile ? 3500 : 9000;
    const positions = new Float32Array(dotCount * 3);
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < dotCount; i++) {
      const y = 1 - (i / (dotCount - 1)) * 2;
      const rSlice = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = goldenAngle * i;
      positions[i * 3] = Math.cos(theta) * rSlice * RADIUS;
      positions[i * 3 + 1] = y * RADIUS;
      positions[i * 3 + 2] = Math.sin(theta) * rSlice * RADIUS;
    }
    const dotGeom = new THREE.BufferGeometry();
    dotGeom.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const dotMat = new THREE.PointsMaterial({
      color: cyanHex,
      size: isMobile ? 0.022 : 0.017,
      transparent: true,
      opacity: isDark ? 0.62 : 0.55,
      sizeAttenuation: true,
      depthWrite: false,
    });
    const dotSphere = new THREE.Points(dotGeom, dotMat);
    globeGroup.add(dotSphere);

    // Fresnel rim glow shell
    const rimGeom = new THREE.SphereGeometry(RADIUS * 1.03, 48, 48);
    const rimMat = new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: new THREE.Color(cyanHex) },
        uIntensity: { value: isDark ? 0.85 : 0.5 },
      },
      vertexShader: `
        varying vec3 vNormalDir;
        varying vec3 vViewDir;
        void main() {
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          vNormalDir = normalize(normalMatrix * normal);
          vViewDir = normalize(-mvPosition.xyz);
          gl_Position = projectionMatrix * mvPosition;
        }
      `,
      fragmentShader: `
        uniform vec3 uColor;
        uniform float uIntensity;
        varying vec3 vNormalDir;
        varying vec3 vViewDir;
        void main() {
          float fresnel = pow(1.0 - max(dot(vNormalDir, vViewDir), 0.0), 3.2);
          gl_FragColor = vec4(uColor, fresnel * uIntensity);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: isDark ? THREE.AdditiveBlending : THREE.NormalBlending,
    });
    const rimMesh = new THREE.Mesh(rimGeom, rimMat);
    globeGroup.add(rimMesh);

    // Ports, centroid orientation, arcs, and travelling points
    const portVectors = PORTS.map(p => latLonToVec3(p.lat, p.lon, RADIUS));
    const centroid = new THREE.Vector3();
    portVectors.forEach(v => centroid.add(v));
    centroid.normalize();
    const baseRotY = Math.atan2(-centroid.x, centroid.z);
    const baseRotX = Math.atan2(centroid.y, Math.hypot(centroid.x, centroid.z));
    globeGroup.rotation.set(baseRotX, baseRotY, 0);

    const markerGeom = new THREE.SphereGeometry(0.032, 16, 16);
    const originMat = new THREE.MeshBasicMaterial({ color: amberHex });
    const destMat = new THREE.MeshBasicMaterial({ color: cyanHex });
    const portMeshes: THREE.Mesh[] = [];

    portVectors.forEach((pos, idx) => {
      const m = new THREE.Mesh(markerGeom, PORTS[idx].origin ? originMat : destMat);
      m.position.copy(pos);
      globeGroup.add(m);
      portMeshes.push(m);
    });

    const originPos = portVectors[0];
    const arcSpecs = [
      { points: buildArcPoints(originPos, portVectors[1], RADIUS), offset: 0 },
      { points: buildArcPoints(originPos, portVectors[2], RADIUS), offset: 0.45 },
    ];

    const arcLineMat = new THREE.LineBasicMaterial({
      color: blueHex,
      transparent: true,
      opacity: isDark ? 0.78 : 0.72,
    });
    const travelerGeom = new THREE.SphereGeometry(0.026, 12, 12);
    const travelerMat = new THREE.MeshBasicMaterial({ color: amberHex });
    const travelers: { mesh: THREE.Mesh; points: THREE.Vector3[]; offset: number }[] = [];
    const arcGeoms: THREE.BufferGeometry[] = [];

    for (const spec of arcSpecs) {
      const lineGeom = new THREE.BufferGeometry().setFromPoints(spec.points);
      arcGeoms.push(lineGeom);
      globeGroup.add(new THREE.Line(lineGeom, arcLineMat));

      const traveler = new THREE.Mesh(travelerGeom, travelerMat);
      traveler.position.copy(spec.points[Math.floor(spec.points.length * 0.5)]);
      globeGroup.add(traveler);
      travelers.push({ mesh: traveler, points: spec.points, offset: spec.offset });
    }

    let width = 360;
    let height = 360;
    const resize = () => {
      const rect = stage.getBoundingClientRect();
      width = Math.max(220, Math.round(rect.width));
      height = Math.max(220, Math.round(rect.height));
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
    };
    resize();

    const ro = new ResizeObserver(resize);
    ro.observe(stage);

    const worldPos = new THREE.Vector3();
    const projected = new THREE.Vector3();
    const updateLabels = () => {
      globeGroup.updateMatrixWorld(true);
      portMeshes.forEach((mesh, idx) => {
        const el = labelRefs.current[idx];
        if (!el) return;
        mesh.getWorldPosition(worldPos);
        projected.copy(worldPos).project(camera);
        const x = (projected.x * 0.5 + 0.5) * width;
        const y = (-projected.y * 0.5 + 0.5) * height;
        el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
        el.style.opacity = worldPos.z > -0.1 ? "1" : "0";
      });
    };

    if (reduced) {
      updateLabels();
      renderer.render(scene, camera);
      return () => {
        ro.disconnect();
        dotGeom.dispose();
        dotMat.dispose();
        rimGeom.dispose();
        rimMat.dispose();
        markerGeom.dispose();
        originMat.dispose();
        destMat.dispose();
        arcGeoms.forEach(g => g.dispose());
        arcLineMat.dispose();
        travelerGeom.dispose();
        travelerMat.dispose();
        renderer.dispose();
        renderer.domElement.remove();
      };
    }

    let targetTiltX = 0;
    let targetTiltY = 0;
    let currentTiltX = 0;
    let currentTiltY = 0;

    const hoverQuery = window.matchMedia("(hover: hover) and (pointer: fine)");
    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch" || !hoverQuery.matches) return;
      const rect = stage.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const nx = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
      const ny = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
      targetTiltY = Math.max(-0.14, Math.min(0.14, nx * 0.14));
      targetTiltX = Math.max(-0.12, Math.min(0.12, ny * 0.12));
    };
    const onPointerLeave = () => {
      targetTiltX = 0;
      targetTiltY = 0;
    };

    stage.addEventListener("pointermove", onPointerMove, { passive: true });
    stage.addEventListener("pointerleave", onPointerLeave, { passive: true });

    let rafId = 0;
    let startTime = performance.now();
    let pausedElapsed = 0;

    const tick = (now: number) => {
      rafId = 0;
      if (document.hidden) return;
      const elapsed = (now - startTime + pausedElapsed) / 1000;

      // Gentle sway keeping ports facing the viewer
      const swayY = Math.sin(elapsed * 0.35) * 0.12;
      const swayX = Math.cos(elapsed * 0.25) * 0.04;
      currentTiltX += (targetTiltX - currentTiltX) * 0.08;
      currentTiltY += (targetTiltY - currentTiltY) * 0.08;

      globeGroup.rotation.set(baseRotX + swayX + currentTiltX, baseRotY + swayY + currentTiltY, 0);

      for (const item of travelers) {
        const t = (elapsed * 0.28 + item.offset) % 1;
        const idx = Math.min(item.points.length - 1, Math.floor(t * (item.points.length - 1)));
        item.mesh.position.copy(item.points[idx]);
      }

      updateLabels();
      renderer.render(scene, camera);
      rafId = window.requestAnimationFrame(tick);
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        if (rafId) {
          window.cancelAnimationFrame(rafId);
          rafId = 0;
        }
        pausedElapsed += performance.now() - startTime;
      } else {
        startTime = performance.now();
        if (!rafId) rafId = window.requestAnimationFrame(tick);
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    if (!document.hidden) {
      rafId = window.requestAnimationFrame(tick);
    } else {
      updateLabels();
      renderer.render(scene, camera);
    }

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      ro.disconnect();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      stage.removeEventListener("pointermove", onPointerMove);
      stage.removeEventListener("pointerleave", onPointerLeave);
      dotGeom.dispose();
      dotMat.dispose();
      rimGeom.dispose();
      rimMat.dispose();
      markerGeom.dispose();
      originMat.dispose();
      destMat.dispose();
      arcGeoms.forEach(g => g.dispose());
      arcLineMat.dispose();
      travelerGeom.dispose();
      travelerMat.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [webglSupported, reduced]);

  if (!webglSupported) {
    return <GlobeFallback />;
  }

  return (
    <div ref={stageRef} className="globe-stage" aria-label="Interactive trade corridor globe">
      {PORTS.map((port, idx) => (
        <span
          key={port.name}
          ref={el => { labelRefs.current[idx] = el; }}
          className={`globe-port-label${port.origin ? " globe-port-origin" : ""}`}
        >
          {port.name}
        </span>
      ))}
    </div>
  );
}
