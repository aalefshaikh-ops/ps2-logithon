import {Repository} from "@/components/repository";

export default async function RepositoryPage({searchParams}: {searchParams: Promise<{q?: string | string[]}>}) {
  const {q} = await searchParams;
  const term = typeof q === "string" ? q : "";
  return <Repository key={term} initialQuery={term}/>;
}
