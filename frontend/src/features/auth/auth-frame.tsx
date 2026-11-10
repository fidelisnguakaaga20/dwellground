import Link from "next/link";
import type { ReactNode } from "react";

export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto min-h-svh max-w-xl px-6 py-10 sm:py-16">
      <Link href="/" className="text-sm font-semibold tracking-[0.15em] text-emerald-900 focus-visible:outline-2 focus-visible:outline-offset-4">
        DWELLGROUND
      </Link>
      <p className="mt-8 rounded-lg border border-amber-800/20 bg-amber-50 px-4 py-3 text-sm text-amber-950">
        Test version — use made-up details only. Do not enter your real name, phone number, address, photos or documents.
      </p>
      <section className="mt-8 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
        {children}
      </section>
      <Link href="/install" className="mt-6 inline-block text-sm text-emerald-900 underline underline-offset-4">Install DWELLGROUND</Link>
    </main>
  );
}
