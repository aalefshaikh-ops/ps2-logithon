import { Placeholder } from "@/components/placeholder";

export default function RulesPage() {
  return (
    <Placeholder
      title="Rules"
      block="S4"
      summary="Dated incentive rules with their source and arithmetic."
      planned={[
        "Rule versions by scheme and HS prefix, with effective dates and source reference",
        "RoDTEP trace: field → rule → formula → amount",
        "Correction simulator that recomputes from the verified value",
      ]}
    />
  );
}
