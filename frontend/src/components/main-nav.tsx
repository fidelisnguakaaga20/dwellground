"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// SRS 32: M1 navigation emphasises Home | Rent | Explore Areas | Saved | Account.
// Static links only: the bar never reads account data, so it is safe on every page.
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

export function MainNav() {
  const path = usePathname() ?? "/";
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
                className={`flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 text-xs focus-visible:outline-2 focus-visible:-outline-offset-4 ${current ? "font-semibold" : "font-medium text-stone-700"}`}
              >
                <span className={`flex h-7 w-12 items-center justify-center rounded-full ${current ? item.on : item.idle}`}>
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
    </nav>
  );
}
