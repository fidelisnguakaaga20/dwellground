import Link from "next/link";

const choices = [
  { title: "Rent a home", text: "Search checked rentals and contact owners.", href: "/listings", action: "Browse rentals" },
  { title: "List my house for rent", text: "We check it before renters can see it.", href: "/register?for=landlord", action: "Start listing" },
  { title: "Learn about an area", text: "Reviewed notes on Abuja neighborhoods.", href: "/areas", action: "Explore areas" },
];

export default function HomePage() {
  return (
    <main className="mx-auto flex max-w-3xl flex-col px-6 py-6 sm:px-10 sm:py-12">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm font-semibold tracking-[0.18em] text-emerald-900">DWELLGROUND</p>
        <span className="rounded-full border border-emerald-900/15 px-3 py-1 text-xs font-medium text-emerald-900">
          In development
        </span>
      </div>
      <h1 className="mt-5 text-3xl font-semibold leading-tight tracking-tight sm:text-5xl">
        Know the area.
        <br />
        Rent direct.
      </h1>
      <p className="mt-3 max-w-lg text-sm leading-relaxed text-stone-600 sm:text-base">
        Explore Abuja neighborhoods and connect with property owners. Rentals appear only after their checks are complete.
      </p>

      <h2 className="mt-5 text-base font-semibold">What would you like to do?</h2>
      <ul className="mt-2 space-y-2">
        {choices.map((choice) => (
          <li key={choice.href} className="rounded-xl border border-stone-200 bg-white px-4 py-3">
            <div className="flex items-center justify-between gap-3">
              <h3 className="font-semibold">{choice.title}</h3>
              <Link href={choice.href} className="shrink-0 rounded-lg bg-emerald-900 px-3 py-1.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">{choice.action}</Link>
            </div>
            <p className="mt-1 text-sm text-stone-600">{choice.text}</p>
          </li>
        ))}
      </ul>

      <nav aria-label="Account" className="mt-4 flex flex-wrap items-center gap-3">
        <Link href="/register" className="rounded-lg bg-emerald-900 px-4 py-2.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">Create account</Link>
        <Link href="/login" className="rounded-lg border border-stone-300 px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4">Sign in</Link>
        <Link href="/install" className="text-sm font-medium text-emerald-900 underline underline-offset-4">Install app</Link>
      </nav>
    </main>
  );
}
