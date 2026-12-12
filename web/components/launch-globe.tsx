"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import * as THREE from "three";
import { feature } from "topojson-client";
import type { GeometryObject, Topology } from "topojson-specification";
import landAtlas from "world-atlas/land-110m.json";
import { useMotionDisabled } from "@/components/ui";

const RADIUS = 1.28;
const INDIA_CENTER: [number, number] = [21, 78];
const TURN_DURATION_SEC = 60;

// 30 land clusters across Asia, Europe, Africa, North America, South America, and Oceania.
const CLUSTERS: ReadonlyArray<readonly [number, number]> = [
  // Asia
  [19.07, 72.88],  // Western India
  [28.61, 77.21],  // Northern India
  [13.08, 80.27],  // Southern India
  [25.20, 55.27],  // Gulf
  [1.35, 103.82],  // Maritime SE Asia
  [13.75, 100.50], // Mainland SE Asia
  [31.23, 121.47], // East China
  [35.68, 139.69], // Japan
  [37.57, 126.98], // Korea
  [55.75, 37.62],  // Western Eurasia
  [52.52, 13.40],  // Central Europe
  // Europe
  [51.51, -0.13],  // North Atlantic Europe
  [48.86, 2.35],   // Western Europe
  [40.42, -3.70],  // Iberia
  [41.90, 12.50],  // Mediterranean Europe
  // Africa
  [30.04, 31.24],  // Northeast Africa
  [33.57, -7.59],  // Northwest Africa
  [6.52, 3.38],    // West Africa
  [-1.29, 36.82],  // East Africa
  [-26.20, 28.04], // Southern Africa
  // North & Central America
  [40.71, -74.01], // US East
  [41.88, -87.63], // North America Interior
  [34.05, -118.24],// US West
  [45.50, -73.57], // Eastern Canada
  [19.43, -99.13], // Mesoamerica
  // South America
  [4.71, -74.07],  // Northern Andes
  [-23.55, -46.63],// Eastern South America
  [-34.60, -58.38],// Southern Cone
  // Oceania
  [-33.87, 151.21],// Eastern Australia
  [-31.95, 115.86],// Western Australia
];

// 35 inter- and intra-continental connections between cluster indices.
const ARC_PAIRS: ReadonlyArray<readonly [number, number]> = [
  [0, 3], [0, 4], [0, 18], [0, 1], [1, 6],
  [2, 4], [3, 15], [3, 14], [4, 5], [4, 6],
  [4, 28], [4, 29], [6, 7], [6, 8], [7, 22],
  [8, 22], [9, 10], [10, 11], [11, 12], [11, 20],
  [11, 23], [12, 13], [13, 16], [13, 25], [15, 18],
  [16, 17], [17, 19], [17, 26], [18, 19], [20, 21],
  [20, 24], [21, 22], [24, 25], [25, 26], [26, 27],
];

type Palette = {
  innerSphere: string;
  cyan: string;
  blue: string;
  violet: string;
  coastOpacity: number;
  gridOpacity: number;
  arcBaseOpacity: number;
};

function getThemePalette(): Palette {
  const isDark =
    typeof document !== "undefined" &&
    document.documentElement.getAttribute("data-theme") === "dark";
  if (isDark) {
    return {
      innerSphere: "#050910",
      cyan: "#22d3ee",
      blue: "#3b82f6",
      violet: "#8b5cf6",
      coastOpacity: 0.24,
      gridOpacity: 0.08,
      arcBaseOpacity: 0.22,
    };
  }
  return {
    innerSphere: "#0c1729",
    cyan: "#0891b2",
    blue: "#2563eb",
    violet: "#6d5efc",
    coastOpacity: 0.30,
    gridOpacity: 0.11,
    arcBaseOpacity: 0.26,
  };
}

function latLonToVec3(lat: number, lon: number, radius: number): THREE.Vector3 {
  const phi = (90 - lat) * (Math.PI / 180);
  const theta = (lon + 180) * (Math.PI / 180);
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta),
  );
}

function unwrapRing(ring: ReadonlyArray<ReadonlyArray<number>>): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  let prevLon = ring[0]?.[0] ?? 0;
  for (let i = 0; i < ring.length; i++) {
    let lon = ring[i][0];
    const lat = ring[i][1];
    while (lon - prevLon > 180) lon -= 360;
    while (lon - prevLon < -180) lon += 360;
    prevLon = lon;
    out.push([lon, lat]);
  }
  return out;
}

function buildLandMask(polygons: number[][][][]): {
  data: Uint8ClampedArray;
  width: number;
  height: number;
} {
  const width = 1024;
  const height = 512;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return { data: new Uint8ClampedArray(width * height * 4), width, height };
  }

  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#ffffff";

  for (const polygon of polygons) {
    const unwrappedRings = polygon.map((ring) => unwrapRing(ring));
    for (const shiftX of [-width, 0, width]) {
      ctx.beginPath();
      for (const ring of unwrappedRings) {
        for (let i = 0; i < ring.length; i++) {
          const x = ((ring[i][0] + 180) / 360) * width + shiftX;
          const y = ((90 - ring[i][1]) / 180) * height;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
      }
      ctx.fill("evenodd");
    }
  }

  return {
    data: ctx.getImageData(0, 0, width, height).data,
    width,
    height,
  };
}

function createSoftDotTexture(): THREE.CanvasTexture {
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    const half = size / 2;
    const grad = ctx.createRadialGradient(half, half, 0, half, half, half);
    grad.addColorStop(0, "rgba(255,255,255,1)");
    grad.addColorStop(0.32, "rgba(255,255,255,0.88)");
    grad.addColorStop(0.7, "rgba(255,255,255,0.22)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.needsUpdate = true;
  return tex;
}

function buildLatLonGridGeometry(radius: number): THREE.BufferGeometry {
  const positions: number[] = [];
  const segs = 72;

  for (let lat = -60; lat <= 60; lat += 30) {
    for (let i = 0; i < segs; i++) {
      const lon0 = -180 + (i / segs) * 360;
      const lon1 = -180 + ((i + 1) / segs) * 360;
      const a = latLonToVec3(lat, lon0, radius);
      const b = latLonToVec3(lat, lon1, radius);
      positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }

  for (let lon = -180; lon < 180; lon += 30) {
    for (let i = 0; i < segs; i++) {
      const lat0 = -84 + (i / segs) * 168;
      const lat1 = -84 + ((i + 1) / segs) * 168;
      const a = latLonToVec3(lat0, lon, radius);
      const b = latLonToVec3(lat1, lon, radius);
      positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  return geo;
}

function buildCoastlineGeometry(polygons: number[][][][], radius: number): THREE.BufferGeometry {
  const positions: number[] = [];
  for (const polygon of polygons) {
    for (const ring of polygon) {
      for (let i = 0; i < ring.length - 1; i++) {
        const [lon0, lat0] = ring[i];
        const [lon1, lat1] = ring[i + 1];
        const a = latLonToVec3(lat0, lon0, radius);
        const b = latLonToVec3(lat1, lon1, radius);
        positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
      }
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  return geo;
}

function createArcCurve(
  from: readonly [number, number],
  to: readonly [number, number],
  baseRadius: number,
): THREE.Vector3[] {
  const start = latLonToVec3(from[0], from[1], baseRadius);
  const end = latLonToVec3(to[0], to[1], baseRadius);
  const angle = Math.max(0.05, start.clone().normalize().angleTo(end.clone().normalize()));
  const lift = Math.min(0.36, 0.08 + angle * 0.17);
  const segments = 48;
  const pts: THREE.Vector3[] = [];

  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    const interp = new THREE.Vector3().lerpVectors(start, end, t).normalize();
    const h = baseRadius + Math.sin(t * Math.PI) * lift;
    pts.push(interp.multiplyScalar(h));
  }
  return pts;
}

let webglSupportCached: boolean | null = null;
function getWebGLSnapshot(): boolean {
  if (webglSupportCached !== null) return webglSupportCached;
  if (typeof window === "undefined") return true;
  try {
    const canvas = document.createElement("canvas");
    webglSupportCached = Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    webglSupportCached = false;
  }
  return webglSupportCached;
}

const subscribeNoop = () => () => {};

function GlobeFallback() {
  return (
    <div className="globe-fallback" aria-hidden="true">
      <div className="globe-fallback-ring">
        <span className="globe-fallback-orbit" />
        <span className="globe-fallback-node globe-fallback-node-a" />
        <span className="globe-fallback-node globe-fallback-node-b" />
        <span className="globe-fallback-node globe-fallback-node-c" />
        <span className="globe-fallback-node globe-fallback-node-d" />
      </div>
    </div>
  );
}

export default function LaunchGlobe() {
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const motionDisabled = useMotionDisabled();
  const webglOk = useSyncExternalStore(
    subscribeNoop,
    getWebGLSnapshot,
    () => true,
  );

  useEffect(() => {
    if (!webglOk) return;
    const stage = stageRef.current;
    const canvas = canvasRef.current;
    if (!stage || !canvas) return;

    stage.removeAttribute("data-ready");

    const isMobile = window.matchMedia("(max-width: 767px)").matches;
    const canHover = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
    const candidateDots = isMobile ? 11000 : 28000;
    const activeArcPairs = isMobile ? ARC_PAIRS.slice(0, 20) : ARC_PAIRS;
    const palette = getThemePalette();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(dpr);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 24);
    camera.position.set(0, 0, 5.55);

    const globeGroup = new THREE.Group();
    globeGroup.rotation.order = "XYZ";
    scene.add(globeGroup);

    const indiaVec = latLonToVec3(INDIA_CENTER[0], INDIA_CENTER[1], 1);
    const baseRotY = Math.atan2(-indiaVec.x, indiaVec.z);
    const baseRotX = Math.atan2(indiaVec.y, Math.hypot(indiaVec.x, indiaVec.z));
    globeGroup.rotation.set(baseRotX, baseRotY, 0);

    // 1. Solid dark inner sphere so far-side features are occluded
    const innerGeo = new THREE.SphereGeometry(RADIUS * 0.992, 56, 40);
    const innerMat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(palette.innerSphere),
    });
    const innerSphere = new THREE.Mesh(innerGeo, innerMat);
    globeGroup.add(innerSphere);

    // 2. Soft Fresnel atmosphere rim glow (cyan / blue)
    const rimGeo = new THREE.SphereGeometry(RADIUS * 1.13, 56, 40);
    const rimMat = new THREE.ShaderMaterial({
      uniforms: {
        uCyan: { value: new THREE.Color(palette.cyan) },
        uBlue: { value: new THREE.Color(palette.blue) },
      },
      vertexShader: `
        varying vec3 vNormal;
        varying vec3 vViewPos;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vNormal = normalize(normalMatrix * normal);
          vViewPos = -mv.xyz;
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        uniform vec3 uCyan;
        uniform vec3 uBlue;
        varying vec3 vNormal;
        varying vec3 vViewPos;
        void main() {
          float rim = pow(clamp(0.74 - dot(normalize(vNormal), normalize(vViewPos)), 0.0, 1.0), 2.8);
          vec3 col = mix(uBlue, uCyan, 0.6);
          gl_FragColor = vec4(col, rim * 0.42);
        }
      `,
      transparent: true,
      depthWrite: false,
      side: THREE.BackSide,
    });
    const rimMesh = new THREE.Mesh(rimGeo, rimMat);
    globeGroup.add(rimMesh);

    // 3. Faint latitude / longitude grid
    const gridGeo = buildLatLonGridGeometry(RADIUS * 0.997);
    const gridMat = new THREE.LineBasicMaterial({
      color: new THREE.Color(palette.blue),
      transparent: true,
      opacity: palette.gridOpacity,
    });
    const gridLines = new THREE.LineSegments(gridGeo, gridMat);
    globeGroup.add(gridLines);

    // 4. Decode TopoJSON land-110m (no network requests, no country borders)
    const landCollection = feature(
      landAtlas as unknown as Topology,
      (landAtlas as unknown as { objects: { land: GeometryObject } }).objects.land,
    );
    const landPolygons: number[][][][] = [];
    if (landCollection.type === "FeatureCollection") {
      for (const feat of landCollection.features) {
        if (feat.geometry.type === "MultiPolygon") {
          for (const poly of feat.geometry.coordinates) {
            landPolygons.push(poly);
          }
        } else if (feat.geometry.type === "Polygon") {
          landPolygons.push(feat.geometry.coordinates);
        }
      }
    }

    // 5. Faint coastlines
    const coastGeo = buildCoastlineGeometry(landPolygons, RADIUS * 1.002);
    const coastMat = new THREE.LineBasicMaterial({
      color: new THREE.Color(palette.cyan),
      transparent: true,
      opacity: palette.coastOpacity,
    });
    const coastLines = new THREE.LineSegments(coastGeo, coastMat);
    globeGroup.add(coastLines);

    // 6. Real continents as glowing dots sampled against equirectangular land mask
    const mask = buildLandMask(landPolygons);
    const cCyan = new THREE.Color(palette.cyan);
    const cBlue = new THREE.Color(palette.blue);
    const cViolet = new THREE.Color(palette.violet);
    const dotPositions: number[] = [];
    const dotColors: number[] = [];
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));

    for (let i = 0; i < candidateDots; i++) {
      const yNorm = 1 - (i / (candidateDots - 1)) * 2;
      const lat = Math.asin(Math.max(-1, Math.min(1, yNorm))) * (180 / Math.PI);
      const rawLon = ((i * goldenAngle) % (Math.PI * 2)) * (180 / Math.PI);
      const lon = ((rawLon + 180) % 360) - 180;

      const px = Math.min(mask.width - 1, Math.max(0, Math.floor(((lon + 180) / 360) * mask.width)));
      const py = Math.min(mask.height - 1, Math.max(0, Math.floor(((90 - lat) / 180) * mask.height)));
      const alpha = mask.data[(py * mask.width + px) * 4 + 3];
      if (alpha < 128) continue;

      const p = latLonToVec3(lat, lon, RADIUS * 1.005);
      dotPositions.push(p.x, p.y, p.z);

      const mixFactor = (Math.sin(lat * 0.11 + lon * 0.07) + 1) * 0.5;
      const col =
        i % 7 === 0
          ? cViolet
          : cBlue.clone().lerp(cCyan, 0.35 + mixFactor * 0.65);
      dotColors.push(col.r, col.g, col.b);
    }

    const dotTexture = createSoftDotTexture();
    const dotGeo = new THREE.BufferGeometry();
    dotGeo.setAttribute("position", new THREE.Float32BufferAttribute(dotPositions, 3));
    dotGeo.setAttribute("color", new THREE.Float32BufferAttribute(dotColors, 3));
    const dotMat = new THREE.PointsMaterial({
      size: isMobile ? 0.029 : 0.024,
      map: dotTexture,
      vertexColors: true,
      transparent: true,
      opacity: 0.9,
      depthWrite: false,
    });
    const landDots = new THREE.Points(dotGeo, dotMat);
    globeGroup.add(landDots);

    // 7. 30 land clusters with bright core + small pulsing satellite points
    const clusterPos: number[] = [];
    const clusterCol: number[] = [];
    const clusterSize: number[] = [];
    const clusterPhase: number[] = [];

    CLUSTERS.forEach(([lat, lon], idx) => {
      const baseCol = idx % 3 === 0 ? cCyan : idx % 3 === 1 ? cBlue : cViolet;
      const phase = (idx * 0.73) % (Math.PI * 2);

      // Core point
      const core = latLonToVec3(lat, lon, RADIUS * 1.012);
      clusterPos.push(core.x, core.y, core.z);
      clusterCol.push(baseCol.r, baseCol.g, baseCol.b);
      clusterSize.push(isMobile ? 16 : 19);
      clusterPhase.push(phase);

      // Small varied satellite points around each core
      const satCount = isMobile ? 4 : 5;
      for (let s = 0; s < satCount; s++) {
        const ang = (s / satCount) * Math.PI * 2 + idx * 0.5;
        const spread = 1.0 + (s % 3) * 0.65;
        const satLat = Math.max(-84, Math.min(84, lat + Math.sin(ang) * spread));
        const satLon = lon + (Math.cos(ang) * spread) / Math.max(0.35, Math.cos((lat * Math.PI) / 180));
        const sat = latLonToVec3(satLat, satLon, RADIUS * 1.01);
        const satCol = baseCol.clone().lerp(cCyan, 0.35);
        clusterPos.push(sat.x, sat.y, sat.z);
        clusterCol.push(satCol.r, satCol.g, satCol.b);
        clusterSize.push(6 + (s % 3) * 2.5);
        clusterPhase.push(phase + s * 0.45);
      }
    });

    const clusterGeo = new THREE.BufferGeometry();
    clusterGeo.setAttribute("position", new THREE.Float32BufferAttribute(clusterPos, 3));
    clusterGeo.setAttribute("aColor", new THREE.Float32BufferAttribute(clusterCol, 3));
    clusterGeo.setAttribute("aSize", new THREE.Float32BufferAttribute(clusterSize, 1));
    clusterGeo.setAttribute("aPhase", new THREE.Float32BufferAttribute(clusterPhase, 1));

    const clusterMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uDpr: { value: dpr },
        uPulseAmp: { value: motionDisabled ? 0 : 1 },
      },
      vertexShader: `
        attribute vec3 aColor;
        attribute float aSize;
        attribute float aPhase;
        uniform float uTime;
        uniform float uDpr;
        uniform float uPulseAmp;
        varying vec3 vColor;
        varying float vAlpha;
        void main() {
          float wave = 0.5 + 0.5 * sin(uTime * 1.9 + aPhase);
          float scale = 1.0 + uPulseAmp * (wave - 0.5) * 0.36;
          vColor = aColor;
          vAlpha = 0.68 + uPulseAmp * wave * 0.32;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = aSize * scale * uDpr * (4.8 / max(1.0, -mv.z));
          gl_Position = projectionMatrix * mv;
        }
      `,
      fragmentShader: `
        varying vec3 vColor;
        varying float vAlpha;
        void main() {
          float d = length(gl_PointCoord - vec2(0.5));
          if (d > 0.5) discard;
          float glow = smoothstep(0.5, 0.05, d);
          gl_FragColor = vec4(vColor, glow * vAlpha);
        }
      `,
      transparent: true,
      depthWrite: false,
    });
    const clusterPoints = new THREE.Points(clusterGeo, clusterMat);
    globeGroup.add(clusterPoints);

    // 8. Raised arcs with staggered travelling light pulses (cyan, blue, violet only)
    const trailSteps = 5;
    const pulseTotalDots = activeArcPairs.length * trailSteps;
    const pulsePositions = new Float32Array(pulseTotalDots * 3);
    const pulseColors = new Float32Array(pulseTotalDots * 3);
    const arcTracks: Array<{
      pts: THREE.Vector3[];
      offset: number;
      speed: number;
      color: THREE.Color;
      geo: THREE.BufferGeometry;
      mat: THREE.LineBasicMaterial;
    }> = [];

    activeArcPairs.forEach(([fromIdx, toIdx], idx) => {
      const from = CLUSTERS[fromIdx];
      const to = CLUSTERS[toIdx];
      const pts = createArcCurve(from, to, RADIUS);
      const col = idx % 3 === 0 ? cCyan : idx % 3 === 1 ? cBlue : cViolet;

      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({
        color: col,
        transparent: true,
        opacity: palette.arcBaseOpacity,
      });
      globeGroup.add(new THREE.Line(geo, mat));

      arcTracks.push({
        pts,
        offset: (idx * 0.173) % 1,
        speed: 0.14 + (idx % 5) * 0.025,
        color: col,
        geo,
        mat,
      });

      for (let t = 0; t < trailSteps; t++) {
        const fade = 1 - t / trailSteps;
        const base = (idx * trailSteps + t) * 3;
        pulseColors[base] = col.r * (0.65 + fade * 0.35);
        pulseColors[base + 1] = col.g * (0.65 + fade * 0.35);
        pulseColors[base + 2] = col.b * (0.65 + fade * 0.35);
      }
    });

    const pulseGeo = new THREE.BufferGeometry();
    pulseGeo.setAttribute("position", new THREE.BufferAttribute(pulsePositions, 3));
    pulseGeo.setAttribute("color", new THREE.BufferAttribute(pulseColors, 3));
    const pulseMat = new THREE.PointsMaterial({
      size: isMobile ? 0.05 : 0.044,
      map: dotTexture,
      vertexColors: true,
      transparent: true,
      opacity: 0.96,
      depthWrite: false,
    });
    const pulsePoints = new THREE.Points(pulseGeo, pulseMat);
    globeGroup.add(pulsePoints);

    const updatePulses = (elapsedSec: number) => {
      const posAttr = pulseGeo.getAttribute("position") as THREE.BufferAttribute;
      for (let i = 0; i < arcTracks.length; i++) {
        const track = arcTracks[i];
        const head = (track.offset + elapsedSec * track.speed) % 1;
        const maxIdx = track.pts.length - 1;
        for (let step = 0; step < trailSteps; step++) {
          const u = (head - step * 0.016 + 1) % 1;
          const exact = u * maxIdx;
          const idx0 = Math.floor(exact);
          const idx1 = Math.min(maxIdx, idx0 + 1);
          const frac = exact - idx0;
          const p0 = track.pts[idx0];
          const p1 = track.pts[idx1];
          const outIdx = i * trailSteps + step;
          posAttr.setXYZ(
            outIdx,
            p0.x + (p1.x - p0.x) * frac,
            p0.y + (p1.y - p0.y) * frac,
            p0.z + (p1.z - p0.z) * frac,
          );
        }
      }
      posAttr.needsUpdate = true;
    };

    const syncSize = () => {
      const w = stage.clientWidth;
      const h = stage.clientHeight;
      if (w <= 0 || h <= 0) return;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    syncSize();
    const ro = new ResizeObserver(syncSize);
    ro.observe(stage);

    let targetTiltX = 0;
    let targetTiltY = 0;
    let currentTiltX = 0;
    let currentTiltY = 0;

    const onPointerMove = (e: PointerEvent) => {
      if (!canHover || motionDisabled) return;
      const rect = stage.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
      targetTiltY = nx * 0.22;
      targetTiltX = ny * 0.14;
    };
    const onPointerLeave = () => {
      targetTiltX = 0;
      targetTiltY = 0;
    };
    stage.addEventListener("pointermove", onPointerMove);
    stage.addEventListener("pointerleave", onPointerLeave);

    const syncTheme = () => {
      const next = getThemePalette();
      innerMat.color.set(next.innerSphere);
      rimMat.uniforms.uCyan.value.set(next.cyan);
      rimMat.uniforms.uBlue.value.set(next.blue);
      gridMat.color.set(next.blue);
      gridMat.opacity = next.gridOpacity;
      coastMat.color.set(next.cyan);
      coastMat.opacity = next.coastOpacity;
      for (let i = 0; i < arcTracks.length; i++) {
        const colHex = i % 3 === 0 ? next.cyan : i % 3 === 1 ? next.blue : next.violet;
        arcTracks[i].mat.color.set(colHex);
        arcTracks[i].mat.opacity = next.arcBaseOpacity;
      }
    };
    const themeObserver = new MutationObserver(syncTheme);
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });

    // Reduced motion: render one still frame and stop
    if (motionDisabled) {
      updatePulses(8);
      clusterMat.uniforms.uTime.value = 0;
      renderer.render(scene, camera);
      stage.dataset.ready = "true";
      return () => {
        ro.disconnect();
        themeObserver.disconnect();
        stage.removeEventListener("pointermove", onPointerMove);
        stage.removeEventListener("pointerleave", onPointerLeave);
        innerGeo.dispose();
        innerMat.dispose();
        rimGeo.dispose();
        rimMat.dispose();
        gridGeo.dispose();
        gridMat.dispose();
        coastGeo.dispose();
        coastMat.dispose();
        dotGeo.dispose();
        dotMat.dispose();
        clusterGeo.dispose();
        clusterMat.dispose();
        pulseGeo.dispose();
        pulseMat.dispose();
        dotTexture.dispose();
        for (const t of arcTracks) {
          t.geo.dispose();
          t.mat.dispose();
        }
        renderer.dispose();
      };
    }

    let rafId = 0;
    let lastNow = performance.now();
    let elapsedSec = 0;
    let readyShown = false;

    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - lastNow) / 1000);
      lastNow = now;
      elapsedSec += dt;

      currentTiltX += (targetTiltX - currentTiltX) * 0.08;
      currentTiltY += (targetTiltY - currentTiltY) * 0.08;

      const spinY = (elapsedSec / TURN_DURATION_SEC) * Math.PI * 2;
      globeGroup.rotation.x = baseRotX + currentTiltX;
      globeGroup.rotation.y = baseRotY + spinY + currentTiltY;

      clusterMat.uniforms.uTime.value = elapsedSec;
      updatePulses(elapsedSec);
      renderer.render(scene, camera);

      if (!readyShown) {
        readyShown = true;
        stage.dataset.ready = "true";
      }

      if (!document.hidden) {
        rafId = requestAnimationFrame(frame);
      }
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      } else if (!rafId) {
        lastNow = performance.now();
        rafId = requestAnimationFrame(frame);
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);

    if (!document.hidden) {
      rafId = requestAnimationFrame(frame);
    } else {
      updatePulses(0);
      renderer.render(scene, camera);
      readyShown = true;
      stage.dataset.ready = "true";
    }

    return () => {
      cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      ro.disconnect();
      themeObserver.disconnect();
      stage.removeEventListener("pointermove", onPointerMove);
      stage.removeEventListener("pointerleave", onPointerLeave);
      innerGeo.dispose();
      innerMat.dispose();
      rimGeo.dispose();
      rimMat.dispose();
      gridGeo.dispose();
      gridMat.dispose();
      coastGeo.dispose();
      coastMat.dispose();
      dotGeo.dispose();
      dotMat.dispose();
      clusterGeo.dispose();
      clusterMat.dispose();
      pulseGeo.dispose();
      pulseMat.dispose();
      dotTexture.dispose();
      for (const t of arcTracks) {
        t.geo.dispose();
        t.mat.dispose();
      }
      renderer.dispose();
    };
  }, [webglOk, motionDisabled]);

  return (
    <div
      ref={stageRef}
      className="globe-stage"
      data-ready={!webglOk ? "true" : undefined}
    >
      {webglOk ? (
        <canvas
          ref={canvasRef}
          className="globe-canvas"
          aria-hidden="true"
        />
      ) : (
        <GlobeFallback />
      )}
    </div>
  );
}
