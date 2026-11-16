import type { NextConfig } from "next";

const backend = new URL(process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8100");
if (!["http:", "https:"].includes(backend.protocol) || backend.username || backend.password) {
  throw new Error("BACKEND_ORIGIN must be an HTTP origin without credentials.");
}

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // The same checked API address, fixed at build time, for server-side public
  // reads (decision 182); referenced only from server code.
  env: { DWELLGROUND_BACKEND_ORIGIN: backend.origin },
  reactStrictMode: true,
  async headers() {
    const privatePages = ["/login", "/register", "/account", "/install", "/test-email-help", "/verify-email", "/reset-password", "/forgot-password", "/verify-phone", "/staff-setup", "/account/security", "/account/closure", "/account/administration", "/account/landlord", "/landlord/properties", "/landlord/properties/:propertyId/costs", "/landlord/properties/:propertyId/photos"];
    privatePages.push("/landlord/properties/:propertyId/availability");
    privatePages.push("/landlord/properties/:propertyId/review");
    privatePages.push("/landlord/properties/:propertyId/details");
    privatePages.push("/account/listing-reviews");
    privatePages.push("/account/geography");
    privatePages.push("/account/verification-assignments");
    privatePages.push("/landlord/properties/:propertyId/location");
    privatePages.push("/account/pilot");
    privatePages.push("/account/area-observations");
    privatePages.push("/account/area-reviews");
    privatePages.push("/account/area-assignments");
    privatePages.push("/account/area-corrections");
    privatePages.push("/account/area-correction-reviews");
    privatePages.push("/account/evidence-policy");
    privatePages.push("/account/evidence-review/:propertyId");
    privatePages.push("/account/visit-photo-review/:propertyId");
    privatePages.push("/account/field-visits/:propertyId");
    privatePages.push("/account/verification-findings/:propertyId");
    privatePages.push("/account/finding-reviews/:propertyId");
    privatePages.push("/account/verification-compensation/:propertyId");
    privatePages.push("/account/publication-decisions/:propertyId");
    privatePages.push("/account/visit-photos/:propertyId");
    privatePages.push("/landlord/properties/:propertyId/visit-photos");
    privatePages.push("/landlord/properties/:propertyId/field-visit");
    privatePages.push("/landlord/properties/:propertyId/evidence");
    // Every page (decision 171): no framing by other sites, no MIME sniffing, HTTPS only
    // once seen over HTTPS (browsers ignore HSTS over plain HTTP), and no camera,
    // microphone or location access. The API sends its own headers, so /api is skipped.
    // Listed first: Next applies the last matching value, so the private pages'
    // stricter Referrer-Policy below still wins.
    const everyPage = {
      source: "/:path((?!api/).*)",
      headers: [
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
        { key: "Strict-Transport-Security", value: "max-age=31536000" },
      ],
    };
    return [everyPage, ...privatePages.map((source) => ({
      source,
      headers: [
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Cache-Control", value: "no-store, private" },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ],
    })), {
      source: "/sw.js",
      headers: [
        { key: "Content-Type", value: "application/javascript; charset=utf-8" },
        { key: "Cache-Control", value: "no-store, no-cache, must-revalidate" },
        { key: "Service-Worker-Allowed", value: "/" },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ],
    }];
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backend.origin}/api/v1/:path*` }];
  },
};

export default nextConfig;
