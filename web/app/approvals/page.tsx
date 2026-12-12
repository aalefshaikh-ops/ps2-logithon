import { Placeholder } from "@/components/placeholder";

export default function ApprovalsPage() {
  return (
    <Placeholder
      title="Approvals"
      block="S5"
      summary="Human sign-off for changes to money fields."
      planned={[
        "Pending list with field, before value, after value and ₹ impact",
        "Approve or reject with a note; every decision written to the audit trail",
        "Applies only to verified record changes, never to extraction",
      ]}
    />
  );
}
