import Link from "next/link";
import {EmptyState} from "@/components/ui";

export default function ShipmentNotFound() {
  return <>
    <header className="page-head"><div><h1>Shipment not found</h1><p>No shipment matches this reference or id.</p></div></header>
    <EmptyState title="Shipment not found" message="Check the reference, for example SHP-0142, or pick a shipment from the queue."/>
    <p className="actions"><Link href="/queue" className="button button-secondary">Back to queue</Link></p>
  </>;
}
