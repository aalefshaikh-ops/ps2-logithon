"use client";
import {Card, ErrorState} from "@/components/ui";

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return <Card><ErrorState message="The page encountered an unexpected error." retry={reset}/></Card>;
}
