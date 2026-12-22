"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

// SRS 32: M1 navigation emphasises Home | Rent | Explore Areas | Saved | Account.
// The links are static. Decision 220: for a signed-in member the bar also reads two counts
// (new messages and viewing requests waiting for an answer) to show one red number on
// Account. Only numbers are read, never names or text, they are kept in memory only, and
// the requests carry no referrer, so a token in a page address never travels with them.
// Each item has its own colour (decision 206); classes are written out in full so the
// style sheet includes them, and every colour keeps WCAG AA contrast.
const ITEMS = [
  {
    href: "/", label: "Home", active: (path: string) => path === "/",
    icon: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    idle: "text-emerald-700", on: "bg-emerald-100 text-emerald-900",
  },
  {
    href: "/listings", label: "Rent", active: (path: string) => path.startsWith("/listings"),
    icon: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm9 16-4-4",
    idle: "text-sky-700", on: "bg-sky-100 text-sky-900",
  },
  {
    href: "/areas", label: "Areas", active: (path: string) => path.startsWith("/areas"),
    icon: "M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12zm0-14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
    idle: "text-amber-700", on: "bg-amber-100 text-amber-900",
  },
  {
    href: "/account/saved-listings", label: "Saved", active: (path: string) => path.startsWith("/account/saved-listings"),
    icon: "M12 20s-7-4.4-9.3-9A5 5 0 0 1 12 6a5 5 0 0 1 9.3 5c-2.3 4.6-9.3 9-9.3 9z",
    idle: "text-rose-700", on: "bg-rose-100 text-rose-900",
  },
  {
    href: "/account",
    label: "Account",
    active: (path: string) =>
      (path.startsWith("/account") && !path.startsWith("/account/saved-listings")) || path.startsWith("/landlord"),
    icon: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21a8 8 0 0 1 16 0",
    idle: "text-violet-700", on: "bg-violet-100 text-violet-900",
  },
];

function useWaiting(path: string) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const options = { credentials: "same-origin", cache: "no-store", referrerPolicy: "no-referrer", signal: controller.signal } as const;
    let member = true;
    const load = async () => {
      // Decision 231: the number refreshes by itself while the page is visible; visitors
      // who are not signed in are asked once only.
      if (!member || document.visibilityState !== "visible") return;
      try {
        const asks = await fetch("/api/v1/auth/enquiries", options);
        if (!asks.ok) { setCount(0); member = asks.status !== 401 && asks.status !== 403; return; }
        const visits = await fetch("/api/v1/auth/viewings", options);
        const unread = ((await asks.json()) as { unread?: number }).unread ?? 0;
        const waiting = visits.ok ? ((await visits.json()) as { needs_response?: number }).needs_response ?? 0 : 0;
        setCount(unread + waiting);
      } catch { /* offline or aborted: keep the last number */ }
    };
    void load();
    const again = () => { void load(); };
    const timer = window.setInterval(again, 30_000);
    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);
    return () => { controller.abort(); window.clearInterval(timer); window.removeEventListener("focus", again); document.removeEventListener("visibilitychange", again); };
  }, [path]);
  return count;
}

export function MainNav() {
  const path = usePathname() ?? "/";
  const waiting = useWaiting(path);
  return (
    <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-40 border-t border-stone-200 bg-white pb-[env(safe-area-inset-bottom)] shadow-[0_-2px_8px_rgba(0,0,0,0.06)] print:hidden">
      <ul className="mx-auto flex max-w-xl">
        {ITEMS.map((item) => {
          const current = item.active(path);
          return (
            <li key={item.href} className="flex-1">
              <Link
                href={item.href}
                aria-current={current ? "page" : undefined}
                aria-describedby={item.href === "/account" && waiting > 0 ? "nav-waiting" : undefined}
                className={`flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 text-xs focus-visible:outline-2 focus-visible:-outline-offset-4 ${current ? "font-semibold" : "font-medium text-stone-700"}`}
              >
                <span className={`relative flex h-7 w-12 items-center justify-center rounded-full ${current ? item.on : item.idle}`}>
                  {item.href === "/account" && waiting > 0 && <span aria-hidden="true" data-testid="nav-waiting-count" className="absolute -right-0.5 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-700 px-1 text-[10px] font-bold leading-none text-white">{waiting > 9 ? "9+" : waiting}</span>}
                  <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d={item.icon} />
                  </svg>
                </span>
                <span className={current ? item.on.split(" ")[1] : undefined}>{item.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
      {waiting > 0 && <span id="nav-waiting" className="sr-only">{waiting === 1 ? "1 new message or viewing request" : `${waiting} new messages or viewing requests`}</span>}
    </nav>
  );
}
