"use client";

// Decision 228: a renter asks for an email when a new house like the one they searched for
// is listed. The alert keeps only the area, type and top yearly rent from the search.
import Link from "next/link";
import { useEffect, useState } from "react";
import { accountMutation } from "@/lib/auth-api";
import { formatNaira } from "@/lib/money";
import type { Query } from "./filters";

type AlertType = "self_contained" | "flat" | "house";
type Alert = { id: string; area_id: string | null; area: string | null; property_type: AlertType | null; max_annual_rent_kobo: number | null; created_at: string; expires_at: string };
type Alerts = { items: Alert[]; limit: number };

const TYPES: Record<AlertType, string> = { self_contained: "Self-contained", flat: "Flat", house: "House" };

export function describe(alert: Pick<Alert, "area" | "property_type" | "max_annual_rent_kobo">) {
  const kind = alert.property_type ? TYPES[alert.property_type] : "Any house";
  const where = alert.area ? ` in ${alert.area}` : " in any open area";
  const rent = alert.max_annual_rent_kobo ? `, up to ${formatNaira(alert.max_annual_rent_kobo).replace(/\.00$/, "")} a year` : "";
  return `${kind}${where}${rent}`;
}

function until(value: string) {
  return new Date(value).toLocaleDateString("en-NG", { timeZone: "Africa/Lagos", day: "numeric", month: "short", year: "numeric" });
}

export function HouseAlerts({ query, areas, member }: { query: Query; areas: { id: string; label: string }[] | null; member: "guest" | "member" }) {
  const [alerts, setAlerts] = useState<Alerts | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (member !== "member") return;
    const controller = new AbortController();
    fetch("/api/v1/auth/house-alerts", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(response => response.ok ? response.json() as Promise<Alerts> : null)
      .then(view => { if (view) setAlerts(view); })
      .catch(() => undefined);
    return () => controller.abort();
  }, [member]);
  const type = query.property_type && query.property_type in TYPES ? query.property_type as AlertType : null;
  const rent = query.max_annual_rent && /^\d{1,13}$/.test(query.max_annual_rent) ? Number(query.max_annual_rent) : null;
  const area = query.area ? areas?.find(item => item.id === query.area) ?? null : null;
  const wanted = describe({ area: area?.label ?? null, property_type: type, max_annual_rent_kobo: rent ? rent * 100 : null });
  async function run(work: () => Promise<Alerts>, done: string) {
    setBusy(true); setProblem(""); setNotice("");
    try { setAlerts(await work()); setNotice(done); }
    catch (failure) { setProblem(failure instanceof Error ? failure.message : "Please try again shortly."); }
    finally { setBusy(false); }
  }
  const full = alerts !== null && alerts.items.length >= alerts.limit;
  return (
    <section aria-labelledby="alerts-heading" className="mt-8 rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4 text-sm">
      <h2 id="alerts-heading" className="text-base font-semibold">Get an email when a new house is listed</h2>
      {member === "guest" && <p className="mt-2"><Link href="/login" className="font-medium text-emerald-900 underline underline-offset-4">Sign in</Link> or <Link href="/register" className="font-medium text-emerald-900 underline underline-offset-4">create a free account</Link> to get an email when a house like this is listed.</p>}
      {member === "member" && <>
        <p className="mt-2">For this search: <span className="font-medium">{wanted}</span>.</p>
        <button type="button" disabled={busy || alerts === null || full || (query.area !== undefined && area === null)}
          onClick={() => void run(() => accountMutation<Alerts>("house-alerts", { area_id: area?.id ?? null, property_type: type, max_annual_rent: rent }), "Alert saved. We will email you when a matching house is listed.")}
          className="mt-3 rounded-lg bg-emerald-900 px-4 py-2 font-semibold text-white disabled:opacity-60">Email me</button>
        {full && <p className="mt-2 text-stone-600">You have {alerts.limit} alerts, the most you can keep. Remove one to add another.</p>}
        {alerts && alerts.items.length > 0 && <div className="mt-4">
          <h3 className="font-medium">Your alerts</h3>
          <ul className="mt-2 space-y-2">{alerts.items.map(alert => <li key={alert.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white p-3">
            <span>{describe(alert)}<span className="block text-xs text-stone-600">Until {until(alert.expires_at)}</span></span>
            <button type="button" disabled={busy} onClick={() => void run(() => accountMutation<Alerts>(`house-alerts/${alert.id}/remove`, {}), "Alert removed.")} className="rounded-lg border border-stone-300 px-3 py-1.5 disabled:opacity-60">Remove</button>
          </li>)}</ul>
        </div>}
      </>}
      {notice && <p role="status" className="mt-3 text-emerald-950">{notice}</p>}
      {problem && <p role="alert" className="mt-3 text-red-900">{problem}</p>}
    </section>
  );
}
