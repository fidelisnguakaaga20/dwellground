import { AuthFrame } from "@/features/auth/auth-frame";
import { ListingWizard } from "@/features/property/listing-wizard";

export const dynamic = "force-dynamic";

export default async function ListPage({ params, searchParams }: { params: Promise<{ propertyId: string }>; searchParams: Promise<{ step?: string | string[] }> }) {
  const { propertyId } = await params;
  const { step } = await searchParams;
  const number = Math.min(6, Math.max(1, Number(Array.isArray(step) ? step[0] : step) || 1));
  return <AuthFrame><ListingWizard key={`${propertyId}-${number}`} propertyId={propertyId} step={number} /></AuthFrame>;
}
