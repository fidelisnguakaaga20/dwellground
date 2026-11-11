import Link from "next/link";

export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-svh max-w-3xl flex-col justify-center px-6 py-16 sm:px-10">
      <p className="mb-10 text-sm font-semibold tracking-[0.18em] text-emerald-900">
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
      <nav aria-label="Account" className="mt-8 flex flex-wrap gap-4">
        <Link href="/register" className="rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4">Create account</Link>
        <Link href="/login" className="rounded-lg border border-stone-300 px-5 py-3 font-medium focus-visible:outline-2 focus-visible:outline-offset-4">Sign in</Link>
      </nav>
      <Link href="/listings" className="mt-6 w-fit font-medium text-emerald-900 underline underline-offset-4">Browse rentals</Link>
      <Link href="/areas" className="mt-3 w-fit font-medium text-emerald-900 underline underline-offset-4">Explore areas</Link>
      <Link href="/install" className="mt-3 w-fit font-medium text-emerald-900 underline underline-offset-4">Install DWELLGROUND</Link>
      <p className="mt-14 text-sm text-stone-600">Abuja, Nigeria</p>
    </main>
  );
}
