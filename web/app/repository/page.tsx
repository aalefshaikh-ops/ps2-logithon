import { Placeholder } from "@/components/placeholder";

export default function RepositoryPage() {
  return (
    <Placeholder
      title="Repository"
      block="S7"
      summary="Search across every document and its history."
      planned={[
        "Full-text search over extracted text (SQLite FTS5), filters by buyer, HS and doc type",
        "Version history per document and past values for the same buyer",
        "Shipment timeline from the audit trail",
      ]}
    />
  );
}
