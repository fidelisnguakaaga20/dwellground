"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountError, accountMutation } from "@/lib/auth-api";

type Step = "agree" | "acknowledge" | "approve" | "withhold" | "pay";
type Reason = "duplicate_submission" | "fabricated_evidence" | "incomplete_work" | "duty_cancelled";
type Item = { assignment_version: number; version: number;
  state: "not_agreed" | "agreed" | "acknowledged" | "approved" | "withheld" | "paid";
  duty_current: boolean; amount_kobo: number | null; currency: "NGN"; withhold_reason: Reason | null;
  payment_reference: string | null; reviewed_checks: number; updated_at: string | null;
  can_agree: boolean; can_acknowledge: boolean; can_approve: boolean; can_withhold: boolean; can_pay: boolean };
type View = { property_id: string; role: "administrator" | "verifier"; server_time: string; items: Item[] };
const states = { not_agreed: "No amount agreed", agreed: "Agreed, waiting for the verifier", acknowledged: "Acknowledged by the verifier", approved: "Approved for payment", withheld: "Withheld", paid: "Paid outside the app" };
const reasons: Record<Reason, string> = { duplicate_submission: "Duplicate submission", fabricated_evidence: "Fabricated evidence", incomplete_work: "Incomplete work", duty_cancelled: "Duty cancelled" };
const naira = (kobo: number) => `₦${(kobo / 100).toLocaleString("en-NG")}`;

export function CompensationView({ propertyId }: { propertyId: string }) {
  const [view, setView] = useState<View | null>(null);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState<Reason | "">("");
  const [reference, setReference] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const path = `verification-compensation/${encodeURIComponent(propertyId)}`;
  const clear = useCallback(() => { generation.current++; setView(null); setNotice(""); }, []);
  const load = useCallback(async (signal?: AbortSignal) => {
    const current = ++generation.current;
    setBusy(true); setView(null);
    try {
      const response = await fetch(`/api/v1/auth/${path}`, { cache: "no-store", credentials: "same-origin", signal });
      const body = await response.json();
      if (!response.ok) throw new AccountError(response.status, body.detail ?? "Compensation records are unavailable.");
      if (signal?.aborted || current !== generation.current) return;
      setView(body as View); setError("");
    } catch (failure) {
      if (signal?.aborted || current !== generation.current) return;
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(failure instanceof Error ? failure.message : "Compensation records are unavailable. Reload before continuing.");
    } finally { if (!signal?.aborted && current === generation.current) setBusy(false); }
  }, [path]);
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => { if (!document.hidden) void load(controller.signal); };
    refresh(); window.addEventListener("focus", refresh); window.addEventListener("pagehide", clear);
    return () => { controller.abort(); clear(); window.removeEventListener("focus", refresh); window.removeEventListener("pagehide", clear); };
  }, [clear, load]);
  async function run(item: Item, step: Step) {
    if (busy) return;
    const extra: Record<string, unknown> = {};
    if (step === "agree") {
      const value = Number(amount);
      if (!Number.isInteger(value) || value < 1 || value > 1_000_000) { setError("Enter a whole naira amount from 1 to 1,000,000."); return; }
      extra.amount_naira = value;
    }
    if (step === "withhold") { if (!reason) { setError("Choose a reason before withholding."); return; } extra.withhold_reason = reason; }
    if (step === "pay") {
      if (!/^[A-Za-z0-9-]{6,40}$/.test(reference)) { setError("Enter the transfer reference: 6 to 40 letters, digits or hyphens."); return; }
      extra.payment_reference = reference;
    }
    const current = ++generation.current; setBusy(true); setError(""); setNotice("");
    try {
      const result = await accountMutation<View>(`${path}/${item.assignment_version}/act`, { expected_version: item.version, action: step, ...extra });
      if (generation.current !== current) return;
      setView(result); setAmount(""); setReason(""); setReference("");
      setNotice("Compensation record updated. No money was moved by this app.");
    } catch (failure) {
      if (generation.current !== current) return;
      setView(null);
      if (failure instanceof AccountError && failure.status === 401) window.location.replace("/login");
      setError(`${failure instanceof Error ? failure.message : "The result is uncertain."} Reload to check whether the change was recorded.`);
    } finally { if (generation.current === current) setBusy(false); }
  }
  const button = "rounded-lg border border-stone-300 px-4 py-3 text-sm disabled:opacity-50";
  const field = "mt-1 block rounded-lg border border-stone-300 bg-white p-2";
  return <div className="min-w-0 break-words">
    <h1 className="text-2xl font-semibold">Verifier compensation</h1>
    <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Generated test duties only. This page records an agreed amount and payment status; it never moves money and never affects findings or publication.</p>
    <p className="mt-4 text-sm">Payment can be approved only after all four checks have an administrator-accepted finding, whatever the outcome.</p>
    {error && <p role="alert" className="mt-4 text-sm text-red-900">{error}</p>}
    {notice && <p role="status" className="mt-4 text-sm text-emerald-900">{notice}</p>}
    <button className={`${button} mt-5`} disabled={busy} onClick={() => void load()}>Reload</button>
    {!view ? <p role="status" className="mt-5">{busy ? "Loading compensation…" : "Reload before continuing."}</p>
      : view.items.length === 0 ? <p className="mt-5 text-sm">{view.role === "verifier" ? "No compensation has been agreed for your duty yet." : "No current duty can receive a new agreement."}</p>
      : view.items.map(item => (
      <section key={item.assignment_version} aria-label={`Duty ${item.assignment_version}`} className="mt-5 space-y-2 rounded-lg border border-stone-200 p-4 text-sm">
        <h2 className="font-semibold">Duty {item.assignment_version}{item.duty_current ? "" : " (no longer current)"}</h2>
        <p data-testid={`compensation-${item.assignment_version}`}>{states[item.state]}{item.amount_kobo !== null ? ` · ${naira(item.amount_kobo)}` : ""}{item.withhold_reason ? ` · ${reasons[item.withhold_reason]}` : ""}</p>
        <p>Reviewed checks: {item.reviewed_checks} of 4</p>
        {item.payment_reference && <p>Transfer reference: {item.payment_reference}</p>}
        {item.can_agree && <div className="flex flex-wrap items-end gap-3">
          <label className="block">Agreed amount (₦)<input aria-label="Agreed amount in naira" inputMode="numeric" className={field} value={amount} onChange={event => setAmount(event.target.value.replace(/\D/g, ""))} /></label>
          <button className={button} disabled={busy} onClick={() => void run(item, "agree")}>Record agreement</button>
        </div>}
        {item.can_acknowledge && <button className={button} disabled={busy} onClick={() => void run(item, "acknowledge")}>Acknowledge amount</button>}
        {view.role === "administrator" && item.state === "acknowledged" && <button className={button} disabled={busy || !item.can_approve} onClick={() => void run(item, "approve")}>Approve for payment</button>}
        {item.can_pay && <div className="flex flex-wrap items-end gap-3">
          <label className="block">Transfer reference<input aria-label="Transfer reference" className={field} value={reference} onChange={event => setReference(event.target.value.trim())} /></label>
          <button className={button} disabled={busy} onClick={() => void run(item, "pay")}>Record payment</button>
        </div>}
        {item.can_withhold && <div className="flex flex-wrap items-end gap-3">
          <label className="block">Reason to withhold<select aria-label="Reason to withhold" className={field} value={reason} onChange={event => setReason(event.target.value as Reason)}><option value="">Choose a reason</option>{Object.entries(reasons).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          <button className={button} disabled={busy} onClick={() => void run(item, "withhold")}>Withhold</button>
        </div>}
      </section>
    ))}
    <Link href="/account/verification-assignments" className="mt-8 inline-block text-sm text-emerald-900 underline">Back to assignments</Link>
  </div>;
}
