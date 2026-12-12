"use client";
import Link from "next/link";
import {useSyncExternalStore} from "react";
import {usePathname, useRouter} from "next/navigation";
import {Archive, ClipboardCheck, Files, ListFilter, MessageSquare, Scale, Search, UserRound} from "lucide-react";
import {ToastProvider} from "@/components/toast";
import {getModelNotice, getServerModelNotice, subscribeModelNotice, USE_MOCKS} from "@/lib/api";

const nav = [
  ["/", "Queue", ListFilter], ["/shipments","Shipments",Files], ["/repository","Repository",Archive],
  ["/approvals","Approvals",ClipboardCheck], ["/chat","Client Chat",MessageSquare], ["/rules","Rules",Scale],
] as const;
export function AppShell({children}: {children: React.ReactNode}) {
  const location = usePathname();
  const router = useRouter();
  const modelNotice = useSyncExternalStore(subscribeModelNotice, getModelNotice, getServerModelNotice);
  return <ToastProvider><div className="app">
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="topbar">
      <Link href="/" className="brand"><span>XportPRO</span><b>/</b><strong>ExportAlpha</strong></Link>
      <form className="global-search" role="search" onSubmit={event => {
        event.preventDefault();
        const term = String(new FormData(event.currentTarget).get("q") ?? "").trim();
        router.push(`/repository?q=${encodeURIComponent(term)}`);
      }}>
        <Search size={15} aria-hidden/><input name="q" aria-label="Search shipments" placeholder="Search shipments…" maxLength={300}/>
      </form>
      <span className="user-chip"><UserRound size={15} aria-hidden/> Export desk</span>
    </header>
    <div className="app-body">
      <nav className="rail" aria-label="Main navigation">
        <ul>{nav.map(([href,label,Icon]) => {
          const current = href === "/" ? location === "/" || location === "/queue" : location === href || location.startsWith(href + "/");
          return <li key={href}><Link href={href} title={label} aria-label={label} aria-current={current ? "page" : undefined}>
            <Icon size={17} strokeWidth={1.8} aria-hidden/><span>{label}</span>
          </Link></li>;
        })}</ul>
        {USE_MOCKS && <div className="rail-mode" title="Synthetic sample data"><span aria-hidden/> <b>Synthetic data</b><small aria-hidden>Demo</small></div>}
      </nav>
      <main id="main" tabIndex={-1}><div className="content">
        {modelNotice && <div role="status" className="card-body tone-warning rounded-control mb-4">
          {modelNotice === "cached" ? "AI model offline — showing cached results" : "AI model offline"}
        </div>}
        {children}</div></main>
    </div>
  </div></ToastProvider>;
}
