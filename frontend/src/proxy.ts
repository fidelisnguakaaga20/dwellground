import { NextResponse, type NextRequest } from "next/server";

// D7 (decision 183): a full script and style policy for every page. Each page
// request gets a fresh random nonce; Next.js adds it to its own inline scripts and
// styles while rendering, and the browser runs only scripts carrying it (plus the
// app's own files they load, through 'strict-dynamic'). Injected markup cannot run
// script. The fixed headers in next.config.ts (frame-ancestors and the rest) still
// apply; browsers enforce every policy sent, so this only narrows what is allowed.
export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.getRandomValues(new Uint8Array(18))).toString("base64");
  const development = process.env.NODE_ENV === "development";
  const policy = [
    "default-src 'self'",
    // React needs eval only for development error details, never in the build.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'nonce-${nonce}'`,
    "img-src 'self' blob: data:",
    "font-src 'self'",
    "connect-src 'self'",
    "worker-src 'self'",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
  const forwarded = new Headers(request.headers);
  forwarded.set("x-nonce", nonce);
  forwarded.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers: forwarded } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = {
  matcher: [
    {
      // Pages only: the API sends its own headers, and static files run no markup.
      source: "/((?!api/|_next/static|_next/image|favicon.ico|icons/|sw.js|manifest.webmanifest).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
