"use client";

// Google sign-in (SRS-A-002, decision 192). Plain links to our own API, which sends the
// browser to Google; no Google script runs on these pages.
import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { PasswordInput } from "@/components/password-input";
import { AccountError, accountMutation } from "@/lib/auth-api";

export type GoogleStatus = { enabled: boolean; linked: boolean; has_password: boolean };
export type ConfirmGoal = "landlord" | "phone" | "closure" | "privacy";

const OUTCOMES: Record<string, { text: string; good?: boolean }> = {
  failed: { text: "Google sign-in did not finish. Please try again." },
  cancelled: { text: "Google sign-in was cancelled." },
  exists: { text: "This email already has an account. Sign in below with its password, then connect Google in Account security." },
  closed: { text: "Sign-up is by invitation during the live test, so a new Google account cannot join yet." },
  unavailable: { text: "This account cannot sign in with Google." },
  linked: { text: "Google is now connected. Next time you can sign in with Google.", good: true },
  already_linked: { text: "Google is already connected to this account." },
  taken: { text: "That Google account is already connected to another DWELLGROUND account." },
  staff: { text: "Staff accounts sign in with a password and authenticator only." },
  confirmed: { text: "Confirmed with Google. Continue within 5 minutes.", good: true },
  stale: { text: "Google did not ask you to sign in again. Please try once more." },
  different: { text: "That is not the Google account connected to this DWELLGROUND account." },
  not_linked: { text: "Google is not connected to this account." },
};

export function useGoogleStatus(): GoogleStatus | null {
  const [status, setStatus] = useState<GoogleStatus | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/api/v1/auth/google", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then((response) => (response.ok ? response.json() : null))
      .then((value: GoogleStatus | null) => { if (!controller.signal.aborted) setStatus(value); })
      .catch(() => { /* Unavailable: Google options simply stay hidden. */ });
    return () => controller.abort();
  }, []);
  return status;
}

export function useGoogleOutcome(): string | null {
  const outcome = useSearchParams().get("google");
  return outcome && outcome in OUTCOMES ? outcome : null;
}

export function GoogleOutcome() {
  const outcome = useGoogleOutcome();
  if (!outcome) return null;
  const { text, good } = OUTCOMES[outcome];
  return <p role={good ? "status" : "alert"} className={`mt-3 rounded-lg border px-3 py-2 text-xs leading-snug ${good ? "border-emerald-200 bg-emerald-50 text-emerald-950" : "border-amber-200 bg-amber-50 text-amber-950"}`}>{text}</p>;
}

function GoogleMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="size-5 shrink-0">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

export function GoogleSignIn({ landlord = false, divider = true, className = "mt-4" }: { landlord?: boolean; divider?: boolean; className?: string }) {
  const status = useGoogleStatus();
  if (!status?.enabled) return null;
  const href = `/api/v1/auth/google/start?purpose=sign_in${landlord ? "&goal=landlord" : ""}`;
  return (
    <div className={className}>
      <a href={href} className="flex w-full items-center justify-center gap-3 rounded-lg border border-stone-300 bg-white px-5 py-2.5 font-medium focus-visible:outline-2 focus-visible:outline-offset-4">
        <GoogleMark />Continue with Google
      </a>
      {divider && <p className="mt-3 flex items-center gap-3 text-xs text-stone-600" aria-hidden="true"><span className="h-px flex-1 bg-stone-300" />or<span className="h-px flex-1 bg-stone-300" /></p>}
    </div>
  );
}

// For actions that ask for the current password: a fresh Google sign-in instead.
export function ConfirmWithGoogle({ goal, status }: { goal: ConfirmGoal; status: GoogleStatus | null }) {
  if (!status?.enabled || !status.linked) return null;
  return (
    <a href={`/api/v1/auth/google/start?purpose=confirm&goal=${goal}`} className="mt-3 flex w-fit items-center gap-2 rounded-lg border border-stone-300 bg-white px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4">
      <GoogleMark />{status.has_password ? "Or confirm with Google instead" : "Confirm it’s you with Google"}
    </a>
  );
}

export function useConfirmedWithGoogle(): boolean {
  return useGoogleOutcome() === "confirmed";
}

type PasswordOrGoogleProps = {
  id: string;
  goal: ConfirmGoal;
  className: string;
  disabled?: boolean;
  name?: string;
  value?: string;
  onChange?: (value: string) => void;
};

// The current password, or (for accounts connected to Google) a fresh Google sign-in.
export function PasswordOrGoogle({ id, goal, className, disabled, name, value, onChange }: PasswordOrGoogleProps) {
  const status = useGoogleStatus();
  const confirmed = useConfirmedWithGoogle();
  const googleOnly = status?.has_password === false;
  return (
    <div>
      {!confirmed && !googleOnly && <>
        <label htmlFor={id} className="block text-sm font-medium">Current password</label>
        <PasswordInput id={id} name={name} autoComplete="current-password" required maxLength={128} disabled={disabled} className={className} {...(onChange ? { value: value ?? "", onChange: (event) => onChange(event.target.value) } : {})} />
      </>}
      <GoogleOutcome />
      {!confirmed && <ConfirmWithGoogle goal={goal} status={status} />}
    </div>
  );
}

// Send the password only when one was typed; otherwise the server uses the Google confirmation.
export function passwordField(password: string): { password?: string } {
  return password ? { password } : {};
}

// Account security: connect or disconnect Google (ordinary accounts only).
export function GoogleConnection() {
  const status = useGoogleStatus();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [removed, setRemoved] = useState(false);
  if (!status?.enabled) return null;
  const linked = status.linked && !removed;
  async function disconnect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setProblem("");
    try {
      await accountMutation("google/unlink", { password });
      setRemoved(true);
    } catch (failure) {
      setProblem(failure instanceof AccountError ? failure.message : "Unable to connect. Please try again.");
    } finally { setPassword(""); setBusy(false); }
  }
  return (
    <section aria-labelledby="google-heading" className="mt-6 rounded-lg border border-stone-200 p-4">
      <h2 id="google-heading" className="font-semibold">Google sign-in</h2>
      <GoogleOutcome />
      {removed && <p role="status" className="mt-3 text-sm">Google is no longer connected.</p>}
      {problem && <p role="alert" className="mt-3 text-sm text-red-900">{problem}</p>}
      {!linked ? <>
        <p className="mt-2 text-sm leading-relaxed text-stone-600">Connect your Google account to sign in with one tap. Google will know when you sign in to DWELLGROUND.</p>
        <a href="/api/v1/auth/google/start?purpose=link" className="mt-3 flex w-fit items-center gap-2 rounded-lg border border-stone-300 bg-white px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4"><GoogleMark />Connect Google</a>
      </> : status.has_password ? <form onSubmit={(event) => void disconnect(event)} className="mt-3 space-y-3" aria-busy={busy}>
        <p className="text-sm">Connected. You can sign in with Google or with your password.</p>
        <div><label htmlFor="google-password" className="block text-sm font-medium">Current password</label><PasswordInput id="google-password" autoComplete="current-password" required maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} disabled={busy} className="mt-2 w-full rounded-lg border border-stone-300 px-3 py-3" /></div>
        <button disabled={busy} className="rounded-lg border border-stone-300 px-4 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Please wait…" : "Disconnect Google"}</button>
      </form> : <p className="mt-2 text-sm leading-relaxed">Connected. You sign in with Google. To disconnect it, first set a password with <a href="/forgot-password" className="text-emerald-900 underline">Forgot password</a>, so you can still sign in.</p>}
    </section>
  );
}
