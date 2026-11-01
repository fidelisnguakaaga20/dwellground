"use client";

import { useEffect, useState } from "react";
import { clearInstallPrompt, existingInstallPrompt, type InstallPrompt } from "@/components/pwa-registration";

export function InstallView() {
  const [prompt, setPrompt] = useState<InstallPrompt | null>(null);
  const [installed, setInstalled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    const media = window.matchMedia("(display-mode: standalone)");
    const update = () => { setInstalled(media.matches || Boolean((navigator as Navigator & { standalone?: boolean }).standalone)); };
    void Promise.resolve().then(() => { update(); setPrompt(existingInstallPrompt()); });
    const available = (event: Event) => { event.preventDefault(); setPrompt(event as InstallPrompt); };
    const complete = () => { setInstalled(true); setPrompt(null); };
    window.addEventListener("beforeinstallprompt", available);
    window.addEventListener("appinstalled", complete);
    media.addEventListener("change", update);
    return () => {
      window.removeEventListener("beforeinstallprompt", available);
      window.removeEventListener("appinstalled", complete);
      media.removeEventListener("change", update);
    };
  }, []);
  async function install() {
    if (!prompt || busy) return;
    setBusy(true);
    try {
      await prompt.prompt();
      const choice = await prompt.userChoice;
      setMessage(choice.outcome === "accepted" ? "Installation requested. Your browser will finish adding DWELLGROUND." : "You can install later using your browser menu.");
    } catch {
      setMessage("Use your browser menu and choose Install app or Add to Home Screen.");
    } finally { clearInstallPrompt(); setPrompt(null); setBusy(false); }
  }
  return (
    <>
      <h1 className="text-2xl font-semibold">Install DWELLGROUND</h1>
      <p className="mt-3 leading-relaxed text-stone-600">Add DWELLGROUND to your home screen for quick access on Android or iPhone.</p>
      {installed ? <p role="status" className="mt-6 rounded-lg bg-emerald-50 p-4">DWELLGROUND is open as an installed app.</p> : prompt && <button onClick={() => void install()} disabled={busy} className="mt-6 rounded-lg bg-emerald-900 px-5 py-3 font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 disabled:opacity-60">{busy ? "Please wait…" : "Install app"}</button>}
      {message && <p role="status" className="mt-4 text-sm">{message}</p>}
      <section className="mt-6 rounded-lg border border-stone-200 p-4"><h2 className="font-semibold">Android</h2><p className="mt-2 text-sm leading-relaxed">Open this site in Chrome. Tap Install app above when available, or open the ⋮ menu and choose Install app or Add to Home screen.</p></section>
      <section className="mt-4 rounded-lg border border-stone-200 p-4"><h2 className="font-semibold">iPhone</h2><p className="mt-2 text-sm leading-relaxed">Open this site in Safari. Tap Share, choose Add to Home Screen, then tap Add. If shown, leave Open as Web App enabled.</p></section>
      <p className="mt-6 rounded-lg bg-amber-50 p-4 text-sm leading-relaxed text-amber-950">This preview runs on your laptop. The address 127.0.0.1 or localhost on a phone points to the phone itself. Both phones need a reachable HTTPS preview address for normal use. Installation does not make the laptop server available remotely.</p>
      <p className="mt-4 text-sm text-stone-600">A live connection is required for account and property functions. Private information is not saved for offline use.</p>
    </>
  );
}
