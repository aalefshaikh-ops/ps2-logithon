"use client";
import Link from "next/link";
import {useContext, useEffect, useState, useSyncExternalStore} from "react";
import {usePathname, useRouter} from "next/navigation";
import {LayoutRouterContext} from "next/dist/shared/lib/app-router-context.shared-runtime";
import {Archive, ClipboardCheck, Files, ListFilter, MessageSquare, Scale, Search, Sun, Moon, UserRound} from "lucide-react";
import {AnimatePresence, LayoutGroup, MotionConfig} from "motion/react";
import {ToastProvider} from "@/components/toast";
import {AuthGate, LAUNCH_GATE_ENABLED, clearDemoSession, useDemoSession} from "@/components/auth-gate";
import {BootLoader, RouteProgressBar} from "@/components/boot-loader";
import {NavTransitionContext} from "@/lib/nav-state";
import {getModelNotice, getServerModelNotice, subscribeModelNotice, API_BASE, USE_MOCKS} from "@/lib/api";

function FrozenRouter({children}: {children: React.ReactNode}) {
  const context = useContext(LayoutRouterContext);
  const [frozen] = useState(context);
  return <LayoutRouterContext.Provider value={frozen}>{children}</LayoutRouterContext.Provider>;
}

function getEnvLabel(apiUrl: string): string {
  const raw = (apiUrl || "").trim();
  if (!raw || raw.startsWith("/")) return "LOCAL";
  let host = raw;
  try {
    host = new URL(raw).hostname.toLowerCase();
  } catch {
    host = raw.replace(/^https?:\/\//i, "").split(/[/:?#]/)[0].toLowerCase();
  }
  if (
    host === "localhost" ||
    host === "0.0.0.0" ||
    host === "::1" ||
    host === "[::1]" ||
    host.endsWith(".local") ||
    /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host) ||
    /^10\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host) ||
    /^192\.168\.\d{1,3}\.\d{1,3}$/.test(host) ||
    /^172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}$/.test(host) ||
    /^169\.254\.\d{1,3}\.\d{1,3}$/.test(host)
  ) {
    return "LOCAL";
  }
  if (host.includes("staging") || host.includes("stage")) return "STAGING";
  return "REMOTE";
}

const nav = [
  ["/", "Queue", ListFilter], ["/shipments","Shipments",Files], ["/repository","Repository",Archive],
  ["/approvals","Approvals",ClipboardCheck], ["/chat","Client Chat",MessageSquare], ["/rules","Rules",Scale],
] as const;
type Theme = "light" | "dark";
const themeListeners = new Set<() => void>();
function subscribeTheme(onChange: () => void) {
  themeListeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => { themeListeners.delete(onChange); window.removeEventListener("storage", onChange); };
}
function getTheme(): Theme { return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark"; }
function getServerTheme(): Theme { return "dark"; }
function subscribeVisibility(onChange: () => void) {
  document.addEventListener("visibilitychange", onChange);
  return () => document.removeEventListener("visibilitychange", onChange);
}
function getPageHidden(): boolean { return typeof document !== "undefined" ? document.hidden : false; }
function getServerPageHidden(): boolean { return false; }
export function AppShell({children}: {children: React.ReactNode}) {
  const location = usePathname();
  const router = useRouter();
  const [navHistory, setNavHistory] = useState<{ prev: string | null; curr: string }>({ prev: null, curr: location });
  if (navHistory.curr !== location) {
    setNavHistory({ prev: navHistory.curr, curr: location });
  }
  const modelNotice = useSyncExternalStore(subscribeModelNotice, getModelNotice, getServerModelNotice);
  const theme = useSyncExternalStore(subscribeTheme, getTheme, getServerTheme);
  const pageHidden = useSyncExternalStore(subscribeVisibility, getPageHidden, getServerPageHidden);
  const sessionOperator = useDemoSession();
  const isLoginRoute = location === "/login";
  const isWelcomeRoute = location === "/welcome";
  const isUnframedRoute = isLoginRoute || isWelcomeRoute;
  const operatorLabel = LAUNCH_GATE_ENABLED && sessionOperator ? sessionOperator : "Export desk";
  const envLabel = getEnvLabel(process.env.NEXT_PUBLIC_API_URL ?? API_BASE);
  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("theme", next); } catch { /* ignore */ }
    themeListeners.forEach((listener) => listener());
  };
  useEffect(() => {
    const hoverQuery = window.matchMedia("(hover: hover) and (pointer: fine)");
    const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let rafId = 0;
    let activeCard: HTMLElement | null = null;
    let pending: { target: EventTarget | null; x: number; y: number } | null = null;

    const clearActive = () => {
      if (activeCard) {
        activeCard.removeAttribute("data-spot");
        activeCard = null;
      }
    };

    const flush = () => {
      rafId = 0;
      if (!pending || !hoverQuery.matches || reduceQuery.matches) {
        clearActive();
        return;
      }
      const card = pending.target instanceof Element ? pending.target.closest<HTMLElement>(".card") : null;
      if (activeCard && activeCard !== card) {
        activeCard.removeAttribute("data-spot");
      }
      if (card) {
        const rect = card.getBoundingClientRect();
        card.style.setProperty("--mx", `${pending.x - rect.left}px`);
        card.style.setProperty("--my", `${pending.y - rect.top}px`);
        card.setAttribute("data-spot", "true");
        activeCard = card;
      } else {
        activeCard = null;
      }
    };

    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch" || !hoverQuery.matches || reduceQuery.matches) {
        clearActive();
        return;
      }
      pending = { target: event.target, x: event.clientX, y: event.clientY };
      if (!rafId) rafId = window.requestAnimationFrame(flush);
    };

    const onPointerOut = (event: PointerEvent) => {
      if (!event.relatedTarget || !(event.relatedTarget instanceof Element) || !event.relatedTarget.closest(".card")) {
        clearActive();
      }
    };

    document.addEventListener("pointermove", onPointerMove, { passive: true });
    document.addEventListener("pointerout", onPointerOut, { passive: true });
    window.addEventListener("blur", clearActive);
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      document.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("pointerout", onPointerOut);
      window.removeEventListener("blur", clearActive);
      clearActive();
    };
  }, []);
  const shellBody = isUnframedRoute ? (
    <main id="main" className={isWelcomeRoute ? "welcome-main" : "login-main"} tabIndex={-1}>{children}</main>
  ) : (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <Link href="/" className="brand">
          <svg className="brand-mark" width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <rect x="2" y="2" width="20" height="20" rx="5" fill="var(--color-accent-soft)" stroke="var(--color-accent)" strokeWidth="1.75" />
            <path d="M7.5 12h8.5m0 0-3.25-3.25M16 12l-3.25 3.25" stroke="var(--color-accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="brand-pro">XportPRO</span>
          <span className="brand-sep" aria-hidden="true">/</span>
          <strong className="brand-sub">ExportAlpha</strong>
        </Link>
        <form className="global-search" role="search" onSubmit={event => {
          event.preventDefault();
          const term = String(new FormData(event.currentTarget).get("q") ?? "").trim();
          router.push(`/repository?q=${encodeURIComponent(term)}`);
        }}>
          <Search size={15} aria-hidden/><input name="q" aria-label="Search shipments" placeholder="Search shipments…" maxLength={300}/>
        </form>
        <div className="topbar-actions">
          {USE_MOCKS && <span className="header-badge header-badge-synthetic" title="Synthetic sample data">SYNTHETIC DATA</span>}
          <span className="header-badge header-badge-env" title={`API: ${API_BASE}`}>{envLabel}</span>
          <button type="button" className="theme-toggle" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} aria-pressed={theme === "dark"}>{theme === "dark" ? <Sun size={16} aria-hidden/> : <Moon size={16} aria-hidden/>}</button>
          {LAUNCH_GATE_ENABLED ? (
            <button
              type="button"
              className="user-chip"
              aria-label={`${operatorLabel} — Sign out`}
              title="Sign out"
              onClick={() => {
                clearDemoSession();
                router.push("/login");
              }}
            >
              <UserRound size={15} aria-hidden/>
              <span className="user-chip-label">{operatorLabel}</span>
              <span className="user-chip-signout">Sign out</span>
            </button>
          ) : (
            <button type="button" className="user-chip" aria-label="Export desk" title="Export desk"><UserRound size={15} aria-hidden/><span className="user-chip-label">Export desk</span></button>
          )}
        </div>
      </header>
      <div className="app-body">
        <nav className="rail" aria-label="Main navigation">
          <ul>{nav.map(([href,label,Icon]) => {
            const current = href === "/" ? location === "/" || location === "/queue" : location === href || location.startsWith(href + "/");
            return <li key={href}><Link href={href} title={label} aria-label={label} aria-current={current ? "page" : undefined}>
              <Icon size={17} strokeWidth={1.8} aria-hidden/><span>{label}</span>
            </Link></li>;
          })}</ul>
        </nav>
        <main id="main" tabIndex={-1}><div className="content">
          {modelNotice && <div role="status" className="card-body tone-warning rounded-control mb-4">
            {modelNotice === "cached" ? "AI model offline — showing cached results" : "AI model offline"}
          </div>}
          <NavTransitionContext.Provider value={navHistory.prev}>
            <LayoutGroup>
              <AnimatePresence mode="wait" initial={false}>
                <FrozenRouter key={location}>{children}</FrozenRouter>
              </AnimatePresence>
            </LayoutGroup>
          </NavTransitionContext.Provider>
        </div></main>
      </div>
    </>
  );
  return <MotionConfig reducedMotion="user"><ToastProvider><div className="app" data-paused={pageHidden ? "true" : undefined}>
    <RouteProgressBar />
    <BootLoader />
    <div className="aurora-blob aurora-blob-1" aria-hidden="true" data-paused={pageHidden ? "true" : undefined} />
    <div className="aurora-blob aurora-blob-2" aria-hidden="true" data-paused={pageHidden ? "true" : undefined} />
    <div className="aurora-blob aurora-blob-3" aria-hidden="true" data-paused={pageHidden ? "true" : undefined} />
    <div className="ambient-grid" aria-hidden="true" data-paused={pageHidden ? "true" : undefined} />
    {isUnframedRoute ? shellBody : <AuthGate>{shellBody}</AuthGate>}
  </div></ToastProvider></MotionConfig>;
}
