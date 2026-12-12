import { GlobePanel } from "@/components/globe-panel";
import { Workspace } from "@/components/workspace";

export default async function ShipmentPage({params, searchParams}: {
  params: Promise<{id:string}>; searchParams: Promise<{document?:string | string[]}>;
}) {
  const [{id}, {document}] = await Promise.all([params, searchParams]);
  const sourceDocumentId = typeof document === "string" && /^\d+$/.test(document) ? Number(document) : undefined;
  return (
    <>
      <Workspace key={`${id}-${sourceDocumentId}`} id={Number(/^\d+$/.test(id) ? id : 0)} sourceDocumentId={sourceDocumentId}/>
      {id === "SHP-0142" ? <GlobePanel originPort="Nhava Sheva" destPort="Jebel Ali" /> : null}
    </>
  );
}
