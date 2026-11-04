"use client";

import { useEffect, useState } from "react";
import { propertyQuery } from "@/lib/auth-api";

export type PublicationReason = "not_approved" | "suspended" | "owner" | "review" | "changed" | "details" | "photos" | "checks" | "coverage" | "availability" | "decision_unavailable";
type Status = { state: "not_approved" | "published" | "not_published" | "suspended"; reasons: PublicationReason[]; approved_at: string | null };

export const reasonText: Record<PublicationReason, string> = {
  not_approved: "No administrator has approved this version.",
  suspended: "An administrator suspended this listing.",
  owner: "The owner account must be active with email and phone confirmed.",
  review: "The submitted review request is no longer current.",
  changed: "The listing changed after approval and needs a new approval.",
  details: "Every amenity and sharing choice must be answered in listing details.",
  photos: "The photographs changed or are not all processed.",
  checks: "Identity, authority, photo/location and visit checks must all be passed and current.",
  coverage: "This area is not in approved pilot coverage.",
  availability: "Availability must be confirmed as available within the last 7 days.",
  decision_unavailable: "The publication record cannot be verified. Contact support.",
};

export function PublicationStatusPanel({ propertyId }: { propertyId: string }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    propertyQuery<Status>(`/${encodeURIComponent(propertyId)}/publication`, controller.signal)
      .then(result => { setStatus(result); setFailed(false); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [propertyId]);
  if (failed) return <p className="mt-4 rounded-lg bg-amber-50 p-4 text-sm">Publication status is unavailable. Treat the listing as not published.</p>;
  if (!status) return <p role="status" className="mt-4 text-sm">Checking publication status…</p>;
  if (status.state === "published") return <p data-testid="publication-status" className="mt-4 rounded-lg bg-emerald-50 p-4 text-sm font-medium text-emerald-950">Published. This approved version stays public while availability is confirmed every 7 days and all checks stay current.</p>;
  return <div data-testid="publication-status" className="mt-4 rounded-lg bg-amber-50 p-4 text-sm text-amber-950">
    <p className="font-medium">{status.state === "suspended" ? "Suspended. Not published." : "Not published."}</p>
    <ul className="mt-2 list-disc space-y-1 pl-5">{status.reasons.map(reason => <li key={reason}>{reasonText[reason]}</li>)}</ul>
  </div>;
}
