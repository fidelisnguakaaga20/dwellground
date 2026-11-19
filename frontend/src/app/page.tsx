import Link from "next/link";

const card = "rounded-xl border border-stone-200 bg-white p-5";
const action = "mt-4 inline-block rounded-lg bg-emerald-900 px-4 py-2.5 text-sm font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4";

export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-svh max-w-3xl flex-col px-6 py-12 sm:px-10">
      <p className="mb-8 text-sm font-semibold tracking-[0.18em] text-emerald-900">
        DWELLGROUND
      </p>
      <span className="mb-5 w-fit rounded-full border border-emerald-900/15 px-3 py-1 text-xs font-medium text-emerald-900">
        In development
      </span>
      <h1 className="max-w-xl text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">
        Know the area.
        <br />
        Rent direct.
      </h1>
      <p className="mt-6 max-w-lg text-lg leading-relaxed text-stone-600">
        A clearer way to explore Abuja neighborhoods and connect with property owners.
        Rentals appear only after their checks are complete.
      </p>

      <h2 className="mt-12 text-xl font-semibold">What would you like to do?</h2>
      <p className="mt-2 text-sm text-stone-600">You can look around without an account. One account can rent and list.</p>
      <ul className="mt-5 grid gap-4 sm:grid-cols-2">
        <li className={card}>
          <h3 className="font-semibold">Rent a home</h3>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">Search Abuja rentals whose checks are complete, save the ones you like and contact the owner directly.</p>
          <Link href="/listings" className={action}>Browse rentals</Link>
        </li>
        <li className={card}>
          <h3 className="font-semibold">List my house for rent</h3>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">Describe your property privately. We check the property and the owner before renters can see it.</p>
          <Link href="/register?for=landlord" className={action}>Start listing</Link>
        </li>
        <li className={`${card} sm:col-span-2`}>
          <h3 className="font-semibold">Learn about an area</h3>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">Read reviewed notes about Abuja neighborhoods before you decide where to live.</p>
          <Link href="/areas" className={action}>Explore areas</Link>
        </li>
      </ul>

      <h2 className="mt-10 text-lg font-semibold">Coming later</h2>
      <ul className="mt-4 grid gap-4 sm:grid-cols-2">
        <li className="rounded-xl border border-dashed border-stone-300 p-5">
          <h3 className="font-semibold">Buy land or a house</h3>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">Not available yet. Renting comes first.</p>
        </li>
        <li className="rounded-xl border border-dashed border-stone-300 p-5">
          <h3 className="font-semibold">Book a short stay</h3>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">Not available yet. Members can tell us whether they would use it on their account page.</p>
        </li>
      </ul>

      <nav aria-label="Account" className="mt-10 flex flex-wrap gap-4">
        <Link href="/register" className="rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">Create account</Link>
        <Link href="/login" className="rounded-lg border border-stone-300 px-5 py-3 font-medium focus-visible:outline-2 focus-visible:outline-offset-4">Sign in</Link>
      </nav>
      <Link href="/install" className="mt-6 w-fit font-medium text-emerald-900 underline underline-offset-4">Install DWELLGROUND</Link>
      <p className="mt-10 text-sm text-stone-600">Abuja, Nigeria</p>
    </main>
  );
}
