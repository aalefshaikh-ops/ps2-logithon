"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { portCoords } from "@/lib/port-coordinates";

interface GlobeProps {
  originPort?: string | null;
  destPort?: string | null;
}

function latLonToVec3(lat: number, lon: number, radius: number): THREE.Vector3 {
  const phi = (90 - lat) * (Math.PI / 180);
  const theta = (lon + 180) * (Math.PI / 180);
  const x = -(radius * Math.sin(phi) * Math.cos(theta));
  const z = radius * Math.sin(phi) * Math.sin(theta);
  const y = radius * Math.cos(phi);
  return new THREE.Vector3(x, y, z);
}

const landRegions: [number, number, number, number][] = [
  [15, 72, -168, -52],
  [-56, 12, -80, -35],
  [36, 71, -10, 45],
  [-35, 37, -18, 52],
  [8, 77, 45, 180],
  [8, 77, -180, -150],
  [-38, -12, 113, 154],
  [-10, 20, 95, 140],
];

function isLand(lat: number, lon: number): boolean {
  for (const [latMin, latMax, lonMin, lonMax] of landRegions) {
    if (lat >= latMin && lat <= latMax && lon >= lonMin && lon <= lonMax) {
      return true;
    }
  }
  return false;
}

export function Globe({ originPort, destPort }: GlobeProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    let gl: WebGLRenderingContext | WebGL2RenderingContext | null = null;
    try {
      gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    } catch {
      return;
    }
    if (!gl) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch {
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    const scene = new THREE.Scene();
    scene.background = null;

    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    camera.position.set(0, 0, 3.2);

    // Globe sphere
    const sphereGeo = new THREE.SphereGeometry(1, 64, 64);
    const sphereMat = new THREE.MeshBasicMaterial({
      color: 0x0f172a,
      transparent: true,
      opacity: 0.08,
    });
    const sphere = new THREE.Mesh(sphereGeo, sphereMat);
    scene.add(sphere);

    // Land dots
    const dotPositions: number[] = [];
    const latStep = 2.5;
    const lonStep = 2.5;
    for (let lat = -85; lat <= 85; lat += latStep) {
      for (let lon = -180; lon < 180; lon += lonStep) {
        if (isLand(lat, lon)) {
          const v = latLonToVec3(lat, lon, 1.001);
          dotPositions.push(v.x, v.y, v.z);
        }
      }
    }
    const dotGeo = new THREE.BufferGeometry();
    dotGeo.setAttribute("position", new THREE.Float32BufferAttribute(dotPositions, 3));
    const dotMat = new THREE.PointsMaterial({
      color: 0x334155,
      size: 0.018,
      sizeAttenuation: true,
    });
    const dots = new THREE.Points(dotGeo, dotMat);
    scene.add(dots);

    // Mark origin and destination ports
    const markerGeos: THREE.BufferGeometry[] = [];
    const markerMats: THREE.Material[] = [];

    const addMarker = (coords: { lat: number; lon: number }, color: number) => {
      const geo = new THREE.SphereGeometry(0.035, 16, 16);
      const mat = new THREE.MeshBasicMaterial({ color });
      const mesh = new THREE.Mesh(geo, mat);
      const pos = latLonToVec3(coords.lat, coords.lon, 1.02);
      mesh.position.copy(pos);
      scene.add(mesh);
      markerGeos.push(geo);
      markerMats.push(mat);
    };

    if (originPort && portCoords[originPort]) {
      addMarker(portCoords[originPort], 0x3b82f6);
    }
    if (destPort && portCoords[destPort]) {
      addMarker(portCoords[destPort], 0xef4444);
    }

    // Resize handler
    const resize = () => {
      const parent = canvas.parentElement;
      if (!parent) return;
      const rect = parent.getBoundingClientRect();
      const w = Math.max(1, rect.width);
      const h = Math.max(1, rect.width);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();

    const ro = new ResizeObserver(resize);
    if (canvas.parentElement) ro.observe(canvas.parentElement);

    // Render loop
    let animId: number;
    function animate() {
      animId = requestAnimationFrame(animate);
      renderer.render(scene, camera);
    }
    animate();

    return () => {
      ro.disconnect();
      cancelAnimationFrame(animId);
      sphereGeo.dispose();
      sphereMat.dispose();
      dotGeo.dispose();
      dotMat.dispose();
      for (const g of markerGeos) g.dispose();
      for (const m of markerMats) m.dispose();
      renderer.dispose();
    };
  }, [originPort, destPort]);

  return (
    <div style={{ width: "100%", maxWidth: 400, margin: "0 auto", aspectRatio: "1" }}>
      <canvas ref={canvasRef} style={{ width: "100%", height: "100%", display: "block" }} />
    </div>
  );
}