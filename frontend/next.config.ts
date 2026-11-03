import type { NextConfig } from "next";

const backend = new URL(process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8000");
if (!["http:", "https:"].includes(backend.protocol) || backend.username || backend.password) {
  throw new Error("BACKEND_ORIGIN must be an HTTP origin without credentials.");
}

const nextConfig: NextConfig = {
  poweredByHeader: false,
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
    return [...privatePages.map((source) => ({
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
