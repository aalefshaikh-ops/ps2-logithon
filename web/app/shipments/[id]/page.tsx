import {Workspace} from "@/components/workspace";

export default async function ShipmentPage({params}: {params: Promise<{id:string}>}) {
  const {id} = await params;
  return <Workspace id={Number(/^\d+$/.test(id) ? id : 0)}/>;
}
