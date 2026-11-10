"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// SRS 32: M1 navigation emphasises Home | Rent | Explore Areas | Saved | Account.
// Static links only: the bar never reads account data, so it is safe on every page.
const ITEMS = [
  { href: "/", label: "Home", active: (path: string) => path === "/" },
  { href: "/listings", label: "Rent", active: (path: string) => path.startsWith("/listings") },
  { href: "/areas", label: "Areas", active: (path: string) => path.startsWith("/areas") },
  { href: "/account/saved-listings", label: "Saved", active: (path: string) => path.startsWith("/account/saved-listings") },
  {
    href: "/account",
    label: "Account",
    active: (path: string) =>
      (path.startsWith("/account") && !path.startsWith("/account/saved-listings")) || path.startsWith("/landlord"),
  },
];

export function MainNav() {
  const path = usePathname() ?? "/";
  return (
    <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-40 border-t border-stone-200 bg-white pb-[env(safe-area-inset-bottom)] print:hidden">
      <ul className="mx-auto flex max-w-xl">
        {ITEMS.map((item) => {
          const current = item.active(path);
          return (
            <li key={item.href} className="flex-1">
              <Link
                href={item.href}
                aria-current={current ? "page" : undefined}
                className={`flex min-h-14 items-center justify-center px-1 text-sm focus-visible:outline-2 focus-visible:-outline-offset-4 ${current ? "font-semibold text-emerald-900 underline decoration-2 underline-offset-8" : "text-stone-700"}`}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
