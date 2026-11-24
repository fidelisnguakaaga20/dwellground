import Link from "next/link";
import type { ReactNode } from "react";

export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-xl px-6 py-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">
        DWELLGROUND
      </Link>
      <section className="mt-8 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
        {children}
      </section>
      <nav aria-label="About DWELLGROUND" className="mt-6 flex flex-wrap gap-x-5 gap-y-2 text-sm">
        <Link href="/install" className="text-emerald-900 underline underline-offset-4">Install DWELLGROUND</Link>
        <Link href="/privacy" className="text-emerald-900 underline underline-offset-4">Privacy notice</Link>
        <Link href="/terms" className="text-emerald-900 underline underline-offset-4">Terms of use</Link>
      </nav>
    </main>
  );
}
