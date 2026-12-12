import {notFound, redirect} from "next/navigation";
import {Workspace} from "@/components/workspace";
import {API_BASE} from "@/lib/api";

// Shipment references like SHP-0142 are resolved to the numeric id by the API, then redirected.
const REF = /^SHP-\d+$/i;

export default async function ShipmentPage({params, searchParams}: {
  params: Promise<{id:string}>; searchParams: Promise<{document?:string | string[]}>;
}) {
  const [{id}, {document}] = await Promise.all([params, searchParams]);
  const sourceDocumentId = typeof document === "string" && /^\d+$/.test(document) ? Number(document) : undefined;
  if (REF.test(id)) {
    let target: number | null = null;
    try {
      const response = await fetch(`${API_BASE}/shipments/by-ref/${encodeURIComponent(id)}`, {cache: "no-store"});
      if (response.ok) target = (await response.json()).id;
    } catch { /* API unreachable: treated as not found */ }
    if (target === null) notFound();
    redirect(`/shipments/${target}${sourceDocumentId ? `?document=${sourceDocumentId}` : ""}`);
  }
  if (!/^\d+$/.test(id) || Number(id) < 1) notFound();
  return <Workspace key={`${id}-${sourceDocumentId}`} id={Number(id)} sourceDocumentId={sourceDocumentId}/>;
}
