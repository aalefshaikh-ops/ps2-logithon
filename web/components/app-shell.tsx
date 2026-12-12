"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV = [
  { href: "/queue", label: "Queue", hint: "Priority worklist" },
  { href: "/shipments", label: "Shipments", hint: "Records and documents" },
  { href: "/repository", label: "Repository", hint: "Search and history" },
  { href: "/approvals", label: "Approvals", hint: "Money-field changes" },
  { href: "/rules", label: "Rules", hint: "Schemes and rates" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-20 border-b border-line bg-surface">
        <div className="flex h-12 items-center gap-3 px-4">
          <Link href="/shipments" className="flex items-baseline gap-2 whitespace-nowrap">
            <span className="text-[13px] font-medium tracking-wide text-muted">XportPRO</span>
            <span className="text-line-strong">/</span>
            <span className="text-[15px] font-semibold text-ink">ExportAlpha</span>
          </Link>
          <span className="hidden h-4 w-px bg-line sm:block" />
          <span className="hidden text-[12px] text-muted sm:block">
            Export documentation · compliance
          </span>
          <div className="ml-auto flex items-center gap-2">
            <span className="rounded-sm border border-line px-2 py-[3px] text-[11px] font-medium tracking-wide text-muted">
              SYNTHETIC DATA
            </span>
            <span className="rounded-sm bg-accent-soft px-2 py-[3px] text-[11px] font-medium text-accent">
              local
            </span>
          </div>
        </div>
      </header>

      <div className="flex flex-1">
        <nav
          aria-label="Main"
          className="w-52 shrink-0 border-r border-line bg-canvas px-2 py-3"
        >
          <ul className="space-y-0.5">
            {NAV.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={`relative block rounded-sm py-[7px] pl-3 pr-2 ${
                      active
                        ? "bg-surface font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-line)]"
                        : "text-muted hover:bg-surface/70 hover:text-ink"
                    }`}
                  >
                    {active && (
                      <span className="absolute left-0 top-1/2 h-4 w-[2px] -translate-y-1/2 bg-accent" />
                    )}
                    <span className="block text-[13px] leading-5">{item.label}</span>
                    <span className="block text-[11px] leading-4 text-faint">{item.hint}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
          <div className="mt-4 border-t border-line px-3 pt-3 text-[11px] leading-4 text-faint">
            Demo build · S1 shell
            <br />
            api: {process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}
          </div>
        </nav>

        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
