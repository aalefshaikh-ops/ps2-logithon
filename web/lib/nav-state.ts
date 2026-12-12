"use client";

import { createContext, useContext } from "react";
import type { QueueItem } from "@/lib/types";

let cachedQueueRows: QueueItem[] | undefined;
let savedQueueScrollY = 0;
const shipmentRefCache = new Map<number, string>();

export function cacheQueueRows(rows: QueueItem[]) {
  cachedQueueRows = rows;
  for (const row of rows) {
    shipmentRefCache.set(row.shipment.id, row.shipment.ref);
  }
}

export function getCachedQueueRows(): QueueItem[] | undefined {
  return cachedQueueRows;
}

export function cacheShipmentRef(id: number, ref: string) {
  shipmentRefCache.set(id, ref);
}

export function getCachedShipmentRef(id: number): string | undefined {
  return shipmentRefCache.get(id);
}

export function saveQueueScroll(y: number) {
  savedQueueScrollY = y;
}

export function getQueueScroll(): number {
  return savedQueueScrollY;
}

export const NavTransitionContext = createContext<string | null>(null);

export function usePreviousPath(): string | null {
  return useContext(NavTransitionContext);
}
