"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { BookOpenCheck, Building2, Gauge, Inbox, ListTodo, LogOut, MessageCircleQuestion, ScrollText, Settings } from "lucide-react";
import { Ask } from "@/components/ask";
import { api, useApi, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";

export type SystemStatus = { agents_configured: boolean; agents_live: boolean; model: string; platform: string; key_name: string; own_key: boolean; runs_open: boolean };

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext)!;
export const useCan = () => { const me = useMe(); return (p: string) => me.permissions.includes(p); };

const NAV = [
  { href: "/", label: "My work", icon: ListTodo }, { href: "/submissions", label: "Submissions", icon: Inbox }, { href: "/clients", label: "Clients", icon: Building2 }, { href: "/dashboard", label: "Dashboard", icon: Gauge },
  { href: "/guide", label: "Appetite guide", icon: BookOpenCheck }, { href: "/audit", label: "Audit log", icon: ScrollText },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [asking, setAsking] = useState(false);
  const { data: me, error } = useApi<Me>("/auth/me");
  const { data: sys, reload } = useApi<SystemStatus>(me ? "/system/status" : null);
  useEffect(() => { window.addEventListener("agent-key-changed", reload); return () => window.removeEventListener("agent-key-changed", reload); }, [reload]);
  if (!me) return <p className="p-8 text-sm text-muted-foreground">{error ?? "Loading…"}</p>;
  return (
    <MeContext.Provider value={me}>
      <div className="flex min-h-screen flex-col lg:flex-row">
        <aside className="flex shrink-0 items-center gap-1 bg-navy px-3 py-2 text-white lg:sticky lg:top-0 lg:h-screen lg:w-52 lg:flex-col lg:items-stretch lg:py-5">
          <Link href="/" className="mr-3 px-2 text-[17px] leading-tight font-bold lg:mb-6">Tarnfield<span className="hidden text-xs font-normal text-white/70 lg:block">Underwriting preparation</span></Link>
          <nav className="flex gap-1 lg:flex-col" aria-label="Main">
            {NAV.map((n) => {
              const on = n.href === "/" ? path === "/" : path.startsWith(n.href);
              return (
                <Link key={n.href} href={n.href} aria-current={on ? "page" : undefined} aria-label={n.label}
                  className={cn("flex items-center gap-2.5 rounded px-2.5 py-2 text-sm font-medium text-white/80 hover:bg-navy-soft hover:text-white", on && "bg-navy-soft text-white")}>
                  <n.icon className="size-4" aria-hidden /><span className="hidden sm:inline">{n.label}</span>
                </Link>
              );
            })}
            <button type="button" aria-expanded={asking} aria-label="Ask a question" onClick={() => setAsking(!asking)} className="flex items-center gap-2.5 rounded bg-white px-2.5 py-2 text-sm font-semibold text-navy hover:bg-white/90 lg:mt-4">
              <MessageCircleQuestion className="size-4" aria-hidden /><span className="hidden sm:inline">Ask a question</span></button>
          </nav>
          <div className="ml-auto flex items-center gap-3 lg:mt-auto lg:ml-0 lg:block lg:px-2">
            <p className="hidden text-sm font-semibold sm:block">{me.name}<span className="block text-xs font-normal text-white/70">{me.role_name}</span></p>
            <button type="button" className="flex items-center gap-2 rounded py-1 text-sm text-white/80 hover:text-white lg:mt-3"
              onClick={async () => { await api("/auth/logout", {}); location.assign("/login"); }}><LogOut className="size-4" aria-hidden />Sign out</button>
          </div>
        </aside>
        <main className="flex min-w-0 flex-1 flex-col lg:h-screen lg:overflow-y-auto">
          {sys && !sys.agents_configured && <p role="alert" className="border-b border-[#ecd48b] bg-[#fdf3d7] px-6 py-2 text-sm">The agents are not configured, so new submissions cannot be assessed. Add your own key in <Link href="/settings" className="font-semibold underline">Settings</Link>, or ask an administrator to set {sys.key_name} on the server.</p>}
          {sys?.agents_configured && !sys.agents_live && <p role="alert" className="bg-[#8f1d16] px-6 py-2 text-sm font-semibold text-white">Test mode: agent output on this server comes from a local test stub, not from {sys.platform}.</p>}
          {children}
        </main>
        <Ask open={asking} onClose={() => setAsking(false)} />
      </div>
    </MeContext.Provider>
  );
}

export const PageHead = ({ title, children }: { title: string; children?: React.ReactNode }) => (
  <header className="flex flex-wrap items-center justify-between gap-3 px-6 pt-6 pb-4"><h1 className="text-2xl font-bold tracking-tight">{title}</h1>{children}</header>
);
