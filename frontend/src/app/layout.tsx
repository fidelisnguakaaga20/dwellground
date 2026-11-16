import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { connection } from "next/server";
import { MainNav } from "@/components/main-nav";
import { PwaRegistration } from "@/components/pwa-registration";
import "./globals.css";

export const metadata: Metadata = {
  title: "DWELLGROUND",
  description: "An independent home and neighborhood information project for Abuja.",
  robots: { index: false, follow: false },
  applicationName: "DWELLGROUND",
  appleWebApp: { capable: true, title: "DWELLGROUND", statusBarStyle: "default" },
  icons: { apple: "/icons/apple-touch-icon.png" },
};

export const viewport: Viewport = { themeColor: "#064e3b", width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  // Every page is drawn per request so it can carry that request's script nonce
  // (D7, decision 183; src/proxy.ts). A page built ahead of time would have none.
  await connection();
  return (
    <html lang="en-NG">
      <body>{children}<MainNav /><PwaRegistration /></body>
    </html>
  );
}
