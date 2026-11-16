import { headers } from "next/headers";

// Server-side first read for public pages (decision 182). The listing and area
// guide pages fetch their public data while the HTML is built, so a phone on a
// slow connection sees the content without waiting for the app code and a second
// round trip. Only public, anonymous API reads use this: no cookies are sent and
// nothing personal is fetched. The visitor's tunnel address header, if any, is
// passed on exactly as the /api proxy does, so each visitor keeps their own read
// limit (the API trusts it only from loopback and only when configured, decision
// 165). Any failure returns null and the page falls back to reading in the browser,
// which shows the usual "not available" or "try again" message.
const BACKEND = process.env.DWELLGROUND_BACKEND_ORIGIN ?? "http://127.0.0.1:8100";

export async function publicFirstRead<T>(path: string): Promise<T | null> {
  const visitor = (await headers()).get("cf-connecting-ip");
  try {
    const response = await fetch(`${BACKEND}/api/v1${path}`, {
      cache: "no-store",
      credentials: "omit",
      headers: { Accept: "application/json", ...(visitor ? { "cf-connecting-ip": visitor } : {}) },
      signal: AbortSignal.timeout(3_000),
    });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}
