import Link from "next/link";

export function Placeholder({
  title,
  block,
  summary,
  planned,
}: {
  title: string;
  block: string;
  summary: string;
  planned: string[];
}) {
  return (
    <div className="px-5 py-4">
      <div className="mb-4">
        <h1 className="text-[16px] font-semibold leading-6 text-ink">{title}</h1>
        <p className="text-[12px] text-muted">{summary}</p>
      </div>

      <div className="max-w-xl rounded-sm border border-line bg-surface px-4 py-4">
        <div className="flex items-center gap-2">
          <span className="rounded-sm border border-line px-1.5 py-[1px] text-[11px] font-medium uppercase tracking-wide text-muted">
            Not built yet
          </span>
          <span className="text-[11px] text-faint">Planned in {block}</span>
        </div>
        <ul className="mt-3 space-y-1 text-[12px] text-muted">
          {planned.map((item) => (
            <li key={item} className="flex gap-2">
              <span className="mt-[7px] h-[3px] w-[3px] shrink-0 rounded-full bg-line-strong" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
        <Link
          href="/shipments"
          className="mt-3 inline-block text-[12px] font-medium text-accent hover:underline"
        >
          Go to Shipments
        </Link>
      </div>
    </div>
  );
}
