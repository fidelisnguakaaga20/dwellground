"use client";

import { useEffect } from "react";

export type InstallPrompt = Event & {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};
let deferredPrompt: InstallPrompt | null = null;
export function existingInstallPrompt() { return deferredPrompt; }
export function clearInstallPrompt() { deferredPrompt = null; }

export function PwaRegistration() {
  useEffect(() => {
    const available = (event: Event) => { event.preventDefault(); deferredPrompt = event as InstallPrompt; };
    window.addEventListener("beforeinstallprompt", available);
    window.addEventListener("appinstalled", clearInstallPrompt);
    if ("serviceWorker" in navigator && window.isSecureContext) {
      void navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" }).catch(() => {
        // Account functions continue to use the live API if registration fails.
      });
    }
    return () => {
      window.removeEventListener("beforeinstallprompt", available);
      window.removeEventListener("appinstalled", clearInstallPrompt);
    };
  }, []);
  return null;
}
