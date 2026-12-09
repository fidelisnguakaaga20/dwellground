import Link from "next/link";

import { GoogleSignIn } from "@/features/auth/google";

// Each choice has its own colour and icon (decision 206). Classes are written out in
// full so the style sheet includes them; every pairing keeps WCAG AA contrast.
const choices = [
  {
    title: "Rent a home", text: "Search rentals and contact owners directly.", href: "/listings", action: "Browse rentals",
    icon: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm9 16-4-4",
    card: "border-sky-200 bg-sky-50", badge: "bg-sky-600", button: "bg-sky-700 hover:bg-sky-800",
  },
  {
    title: "List my house for rent", text: "List it in minutes. No agent, no fee.", href: "/register?for=landlord", action: "Start listing",
    icon: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
    card: "border-orange-200 bg-orange-50", badge: "bg-orange-600", button: "bg-orange-700 hover:bg-orange-800",
  },
  {
    title: "Learn about an area", text: "Houses in each area, and what owners say.", href: "/areas", action: "Explore areas",
    icon: "M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12zm0-14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
    card: "border-violet-200 bg-violet-50", badge: "bg-violet-600", button: "bg-violet-700 hover:bg-violet-800",
  },
];

function Icon({ path }: { path: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <path d={path} />
    </svg>
  );
}

export default function HomePage() {
  return (
    <main className="mx-auto flex max-w-3xl flex-col px-4 pb-6 pt-3 sm:px-10 sm:py-12">
      <header className="rounded-2xl bg-gradient-to-br from-emerald-900 via-emerald-800 to-teal-700 px-4 pb-3 pt-2.5 text-white shadow-md sm:p-8">
        <p className="text-xs font-semibold tracking-[0.2em] text-emerald-100">DWELLGROUND</p>
        <h1 className="mt-1 text-[1.75rem] font-bold leading-tight tracking-tight sm:text-5xl">
          Know the area.
          <br />
          <span className="text-amber-300">Rent direct.</span>
        </h1>
      </header>
      <p className="mt-2 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm leading-snug text-amber-950 sm:text-base">
        <span aria-hidden="true" className="mt-0.5 shrink-0 rounded-full bg-amber-500 px-1.5 text-xs font-bold text-amber-950">₦0</span>
        <span>Explore Abuja neighborhoods and connect with property owners. <strong>No agency fees.</strong></span>
      </p>

      <h2 className="mt-3 text-base font-semibold">What would you like to do?</h2>
      <ul className="mt-1.5 space-y-2">
        {choices.map((choice) => (
          <li key={choice.href} className={`rounded-xl border px-3 py-2 ${choice.card}`}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 font-semibold text-stone-900">
                <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-white ${choice.badge}`}><Icon path={choice.icon} /></span>
                {choice.title}
              </h3>
              <Link href={choice.href} className={`shrink-0 rounded-lg px-3 py-1.5 text-sm font-medium text-white shadow-sm focus-visible:outline-2 focus-visible:outline-offset-4 ${choice.button}`}>{choice.action}</Link>
            </div>
            <p className="mt-0.5 pl-9 text-sm text-stone-700">{choice.text}</p>
          </li>
        ))}
      </ul>

      <nav aria-label="Account" className="mt-3 flex flex-wrap items-center gap-3">
        <Link href="/register" className="rounded-lg bg-emerald-900 px-4 py-2.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">Create account</Link>
        <Link href="/login" className="rounded-lg border border-stone-300 bg-white px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4">Sign in</Link>
        <Link href="/install" className="text-sm font-medium text-emerald-900 underline underline-offset-4">Install app</Link>
      </nav>
      <GoogleSignIn divider={false} className="mt-2 sm:max-w-sm" />
    </main>
  );
}
