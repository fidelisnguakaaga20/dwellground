import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/", name: "DWELLGROUND", short_name: "DWELLGROUND",
    description: "Homes and neighborhood information for Abuja. Local development preview.",
    lang: "en-NG", start_url: "/", scope: "/", display: "standalone",
    background_color: "#f8f7f3", theme_color: "#064e3b", prefer_related_applications: false,
    icons: [
      { src: "/icons/dwellground-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/dwellground-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icons/dwellground-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
