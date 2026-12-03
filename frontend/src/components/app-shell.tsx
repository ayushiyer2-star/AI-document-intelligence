"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ChevronsLeft, ChevronsRight, CircleAlert, CircleCheck, CircleX, Loader2, LogOut, Menu, Search, Sparkles, Upload, X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { CommandPalette } from "@/components/command-palette";
import { ThemeToggle } from "@/components/theme-toggle";
import { authEnabled, useAuth } from "@/lib/auth";
import { useHealth } from "@/lib/health";
import { NAV_GROUPS, navFor } from "@/lib/nav";
import { cn } from "@/lib/utils";

function Brand({ collapsed }: { collapsed?: boolean }) {
  return (
    <Link href="/" className="flex items-center gap-2.5 px-2">
      <span className="relative grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-sky-500 text-white shadow-[0_8px_24px_-6px_rgb(99_102_241/0.7)]">
        <Sparkles className="h-4 w-4" />
      </span>
      {!collapsed && (
        <span className="leading-tight">
          <span className="block text-[15px] font-semibold tracking-tight">DocIntel</span>
          <span className="block text-[11px] text-muted-foreground">Document Intelligence</span>
        </span>
      )}
    </Link>
  );
}

function NavLinks({ collapsed, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { me, can } = useAuth();
  const current = navFor(pathname);
  return (
    <nav className="flex flex-col gap-5">
      {NAV_GROUPS.map((group) => {
        const items = group.items.filter((n) => !n.permission || !me || can(n.permission));
        if (!items.length) return null;
        return (
          <div key={group.title}>
            {!collapsed && <div className="mb-1.5 px-3 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-muted-foreground/80">{group.title}</div>}
            <div className="flex flex-col gap-0.5">
              {items.map(({ href, label, icon: Icon }) => {
                const active = current?.href === href;
                return (
                  <Link
                    key={href}
                    href={href}
                    onClick={onNavigate}
                    title={collapsed ? label : undefined}
                    className={cn(
                      "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-all hover:bg-white/50 hover:text-foreground dark:hover:bg-white/[0.06]",
                      active && "bg-white/75 text-foreground shadow-sm dark:bg-white/[0.1]",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    {active && <span className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-gradient-to-b from-indigo-500 to-sky-400" />}
                    <Icon className={cn("h-[18px] w-[18px] shrink-0", active && "text-primary")} />
                    {!collapsed && <span className="truncate">{label}</span>}
                  </Link>
                );
              })}
            </div>
          </div>
        );
      })}
    </nav>
  );
}

function UserCard({ collapsed }: { collapsed?: boolean }) {
  const { me, logout } = useAuth();
  if (!me) return null;
  const initials = me.username.slice(0, 2).toUpperCase();
  return (
    <div className={cn("glass-subtle flex items-center gap-2.5 rounded-xl p-2.5", collapsed && "justify-center p-1.5")}>
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-sky-400 to-indigo-500 text-xs font-semibold text-white">{initials}</span>
      {!collapsed && (
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium">{me.username}</div>
          <div className="truncate text-[11px] capitalize text-muted-foreground">{me.roles.join(" · ") || "no roles"}</div>
        </div>
      )}
      {!collapsed && authEnabled && (
        <button onClick={logout} className="text-muted-foreground hover:text-foreground" aria-label="Sign out" title="Sign out">
          <LogOut className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}

function HealthPill() {
  const h = useHealth();
  let icon = <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />;
  let label = "Checking…";
  let detail = "";
  if (h.state === "offline") {
    icon = <CircleX className="h-3.5 w-3.5" style={{ color: "var(--status-critical)" }} />;
    label = "API offline";
    detail = h.error;
  } else if (h.state === "ready") {
    const c = h.health.checks;
    const down: string[] = (["postgres", "qdrant", "elasticsearch", "redis"] as const).filter((k) => !c[k]);
    if (!c.llm.ok) down.push("Claude");
    if (down.length === 0) {
      icon = <CircleCheck className="h-3.5 w-3.5" style={{ color: "var(--status-good)" }} />;
      label = "All systems operational";
    } else {
      icon = <CircleAlert className="h-3.5 w-3.5" style={{ color: "var(--status-warning)" }} />;
      label = `Degraded · ${down.join(", ")}`;
    }
    detail = `AI: Claude (${c.llm.display_name ?? c.llm.configured})${c.llm.error ? ` · ${c.llm.error}` : ""}`;
  }
  return (
    <Link href="/system" title={detail} className="glass-subtle hidden h-9 items-center gap-2 rounded-lg px-3 text-xs font-medium lg:flex">
      {icon}
      <span className="max-w-48 truncate">{label}</span>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { can } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const current = navFor(pathname);

  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem("sidebar-collapsed") === "1");
    } catch {}
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => setMobileOpen(false), [pathname]);

  function toggleCollapsed() {
    setCollapsed((c) => {
      try {
        localStorage.setItem("sidebar-collapsed", c ? "0" : "1");
      } catch {}
      return !c;
    });
  }

  return (
    <div className="flex min-h-screen">
      {/* Background */}
      <div className="mesh" aria-hidden>
        <div className="mesh-orb left-[10%] top-[30%] h-72 w-72 bg-indigo-400/40 dark:bg-indigo-600/25" />
        <div className="mesh-orb right-[12%] top-[55%] h-80 w-80 bg-sky-300/40 [animation-delay:-8s] dark:bg-sky-600/20" />
      </div>

      {/* Desktop sidebar */}
      <aside
        className={cn(
          "glass sticky top-0 z-30 m-3 mr-0 hidden h-[calc(100vh-1.5rem)] shrink-0 flex-col rounded-2xl p-3 transition-[width] duration-300 md:flex",
          collapsed ? "w-[72px]" : "w-64",
        )}
      >
        <div className={cn("flex items-center justify-between pb-5 pt-1", collapsed && "justify-center")}>
          <Brand collapsed={collapsed} />
        </div>
        <div className="-mx-1 flex-1 overflow-y-auto px-1">
          <NavLinks collapsed={collapsed} />
        </div>
        <div className="mt-3 space-y-2">
          <UserCard collapsed={collapsed} />
          <button
            onClick={toggleCollapsed}
            className="flex w-full items-center justify-center gap-2 rounded-lg py-1.5 text-xs text-muted-foreground hover:bg-white/50 hover:text-foreground dark:hover:bg-white/[0.06]"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronsRight className="h-4 w-4" /> : <><ChevronsLeft className="h-4 w-4" /> Collapse</>}
          </button>
        </div>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 bg-black/30 backdrop-blur-sm md:hidden" onClick={() => setMobileOpen(false)}>
          <aside className="glass-strong animate-fade-up m-3 flex h-[calc(100vh-1.5rem)] w-72 flex-col rounded-2xl p-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between pb-5 pt-1">
              <Brand />
              <button onClick={() => setMobileOpen(false)} aria-label="Close menu" className="p-1 text-muted-foreground"><X className="h-5 w-5" /></button>
            </div>
            <div className="flex-1 overflow-y-auto"><NavLinks onNavigate={() => setMobileOpen(false)} /></div>
            <UserCard />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar */}
        <header className="sticky top-0 z-20 px-3 pt-3 md:px-4">
          <div className="glass flex h-14 items-center gap-2 rounded-2xl px-3 md:px-4">
            <button className="p-1 text-muted-foreground md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold">{current?.label ?? "DocIntel"}</div>
              <div className="hidden truncate text-xs text-muted-foreground sm:block">{current?.description}</div>
            </div>
            <button
              onClick={() => setPaletteOpen(true)}
              className="glass-subtle ml-auto flex h-9 w-9 items-center gap-2 rounded-lg px-2.5 text-sm text-muted-foreground transition-colors hover:text-foreground sm:w-64"
            >
              <Search className="h-4 w-4 shrink-0" />
              <span className="hidden flex-1 text-left sm:inline">Search or jump to…</span>
              <kbd className="hidden rounded border border-foreground/15 px-1.5 text-[10px] sm:inline">Ctrl K</kbd>
            </button>
            <HealthPill />
            {can("documents:write") && (
              <Button asChild size="sm" className="hidden h-9 sm:inline-flex">
                <Link href="/documents?upload=1"><Upload /> Upload</Link>
              </Button>
            )}
            <div className="hidden sm:block"><ThemeToggle /></div>
          </div>
        </header>

        <main key={pathname} className="animate-fade-up min-w-0 flex-1 px-3 pb-10 pt-5 md:px-6 md:pt-6">{children}</main>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
