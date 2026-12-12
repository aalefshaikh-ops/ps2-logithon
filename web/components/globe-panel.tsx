"use client";

import dynamic from "next/dynamic";

const Globe = dynamic(() => import("./globe").then((m) => m.Globe), {
  ssr: false,
});

export function GlobePanel({ originPort, destPort }: { originPort: string; destPort: string }) {
  return <Globe originPort={originPort} destPort={destPort} />;
}
