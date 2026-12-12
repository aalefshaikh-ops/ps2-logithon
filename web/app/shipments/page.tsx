"use client";

import { useCallback, useEffect, useState } from "react";
import { API_BASE, api, type Shipment } from "@/lib/api";

type LoadState = "loading" | "ready" | "error";

const DATE = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function formatDeadline(value: string | null): string {
  if (!value) return "—";
  // The API stores deadline as wall-clock time without a zone; format it as given.
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return DATE.format(parsed);
}

function Lane({ shipment }: { shipment: Shipment }) {
  const from = shipment.origin_port ?? "—";
  const to = shipment.dest_port ?? shipment.dest_country ?? "—";
  return (
    <span className="whitespace-nowrap">
      {from} <span className="text-faint">→</span> {to}
    </span>
  );
}

function Cells({ shipment }: { shipment: Shipment }) {
  return (
    <>
      <td className="py-[7px] pl-4 pr-3 font-mono text-[12px] font-medium text-ink">{shipment.ref}</td>
      <td className="px-3 py-[7px] text-muted">Client #{shipment.client_id}</td>
      <td className="px-3 py-[7px]">
        <span className="rounded-sm border border-line px-1.5 py-[1px] text-[11px] text-muted">
          {shipment.cargo_type}
        </span>
      </td>
      <td className="max-w-[34ch] truncate px-3 py-[7px]" title={shipment.product ?? undefined}>
        {shipment.product ?? <span className="text-faint">—</span>}
      </td>
      <td className="px-3 py-[7px] text-muted">
        <Lane shipment={shipment} />
      </td>
      <td className="px-3 py-[7px] text-muted">{shipment.incoterm ?? "—"}</td>
      <td className="px-3 py-[7px]">{shipment.currency ?? <span className="text-faint">—</span>}</td>
      <td className="num px-3 py-[7px] whitespace-nowrap text-muted">
        {formatDeadline(shipment.filing_deadline)}
      </td>
      <td className="px-3 py-[7px]">
        {shipment.priority_level ? (
          <span className="num whitespace-nowrap font-medium text-ink">
            {shipment.priority_level}
            {shipment.priority_score !== null && (
              <span className="ml-1 font-normal text-faint">{Math.round(shipment.priority_score)}</span>
            )}
          </span>
        ) : (
          <span className="text-faint">—</span>
        )}
      </td>
      <td className="px-3 py-[7px] pr-4 text-muted">{shipment.status}</td>
    </>
  );
}

const COLUMNS = [
  "Ref",
  "Client",
  "Cargo",
  "Product",
  "Lane",
  "Incoterm",
  "Ccy",
  "Filing deadline",
  "Priority",
  "Status",
];

export default function ShipmentsPage() {
  const [state, setState] = useState<LoadState>("loading");
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [error, setError] = useState<string>("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const rows = await api.listShipments();
      setShipments(rows);
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="px-5 py-4">
      <div className="mb-3 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-[16px] font-semibold leading-6 text-ink">Shipments</h1>
          <p className="text-[12px] text-muted">
            One record per export shipment. Documents, checks and incentive traces attach to it.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {state === "ready" && (
            <span className="num text-[12px] text-muted">
              {shipments.length} {shipments.length === 1 ? "record" : "records"}
            </span>
          )}
          <button
            type="button"
            onClick={() => void load()}
            disabled={state === "loading"}
            className="rounded-sm border border-line bg-surface px-2.5 py-1 text-[12px] font-medium text-ink hover:border-line-strong disabled:opacity-50"
          >
            Refresh
          </button>
        </div>
      </div>

      <div className="overflow-hidden rounded-sm border border-line bg-surface">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-line bg-canvas/60 text-[11px] uppercase tracking-wide text-muted">
                {COLUMNS.map((label) => (
                  <th
                    key={label}
                    scope="col"
                    className={`whitespace-nowrap py-[6px] font-medium ${
                      label === "Ref" ? "pl-4 pr-3" : label === "Status" ? "px-3 pr-4" : "px-3"
                    }`}
                  >
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {state === "loading" &&
                [0, 1, 2].map((row) => (
                  <tr key={row} className="border-b border-line last:border-0">
                    <td colSpan={COLUMNS.length} className="py-[7px] pl-4 pr-4">
                      <div className="h-3 w-full max-w-[420px] rounded-sm bg-canvas" />
                    </td>
                  </tr>
                ))}

              {state === "error" && (
                <tr>
                  <td colSpan={COLUMNS.length} className="px-4 py-6">
                    <p className="text-[13px] font-medium text-ink">Could not load shipments.</p>
                    <p className="mt-1 text-[12px] text-muted">{error}</p>
                    <p className="mt-1 text-[12px] text-faint">
                      Start the API with <span className="font-mono">make api</span> (base {API_BASE}).
                    </p>
                    <button
                      type="button"
                      onClick={() => void load()}
                      className="mt-3 rounded-sm bg-accent px-2.5 py-1 text-[12px] font-medium text-white hover:opacity-90"
                    >
                      Try again
                    </button>
                  </td>
                </tr>
              )}

              {state === "ready" && shipments.length === 0 && (
                <tr>
                  <td colSpan={COLUMNS.length} className="px-4 py-6">
                    <p className="text-[13px] font-medium text-ink">No shipments yet.</p>
                    <p className="mt-1 text-[12px] text-muted">
                      Seed the demo data with <span className="font-mono">make seed</span>, then refresh.
                    </p>
                  </td>
                </tr>
              )}

              {state === "ready" &&
                shipments.map((shipment) => (
                  <tr key={shipment.id} className="border-b border-line last:border-0 hover:bg-canvas/50">
                    <Cells shipment={shipment} />
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      </div>

      {state === "ready" && shipments.length > 0 && (
        <p className="mt-2 text-[11px] text-faint">
          Sample data is synthetic. Priority and issues fill in from the rules engine in later blocks.
        </p>
      )}
    </div>
  );
}
