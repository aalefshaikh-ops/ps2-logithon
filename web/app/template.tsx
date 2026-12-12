"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { motion } from "motion/react";
import { useMotionDisabled } from "@/components/ui";
import { usePreviousPath } from "@/lib/nav-state";

const shipmentDetailRe = /^\/shipments\/\d+$/;
const queueOrListRe = /^(\/|\/queue|\/shipments)$/;

export default function Template({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const prevPath = usePreviousPath();
  const reduced = useMotionDisabled();

  const isShipment = shipmentDetailRe.test(pathname);
  const fromShipment = Boolean(prevPath && shipmentDetailRe.test(prevPath));
  const returningToList = fromShipment && queueOrListRe.test(pathname);

  const initial = reduced
    ? false
    : isShipment
      ? { opacity: 0, x: 24 }
      : returningToList
        ? { opacity: 0, x: -24 }
        : { opacity: 0, y: 4 };

  const animate = reduced
    ? { opacity: 1, x: 0, y: 0, transition: { duration: 0 } }
    : isShipment || returningToList
      ? { opacity: 1, x: 0, y: 0, transition: { duration: 0.3, ease: "easeOut" as const } }
      : { opacity: 1, x: 0, y: 0, transition: { duration: 0.2, ease: "easeOut" as const } };

  const exit = reduced
    ? { opacity: 1, transition: { duration: 0 } }
    : isShipment
      ? { opacity: 0, x: 24, transition: { duration: 0.3, ease: "easeIn" as const } }
      : { opacity: 0, transition: { duration: 0.12, ease: "easeIn" as const } };

  return (
    <motion.div
      key={pathname}
      className="route-stage"
      initial={initial}
      animate={animate}
      exit={exit}
    >
      {children}
    </motion.div>
  );
}
