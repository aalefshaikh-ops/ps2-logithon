import { Placeholder } from "@/components/placeholder";

export default function QueuePage() {
  return (
    <Placeholder
      title="Queue"
      block="S4"
      summary="Shipments ranked by deadline, open issues and money at risk."
      planned={[
        "Deterministic priority score with a factor breakdown per shipment",
        "P0–P3 levels and overrides for missing regulatory documents",
        "Next action per item, linked to the shipment record",
      ]}
    />
  );
}
