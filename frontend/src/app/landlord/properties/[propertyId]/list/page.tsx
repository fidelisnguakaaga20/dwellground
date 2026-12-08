import { AuthFrame } from "@/features/auth/auth-frame";
import { ListingForm } from "@/features/property/listing-form";

export const dynamic = "force-dynamic";

// Decision 215: one page holds the whole listing form; old "?step=" links still open it.
export default async function ListPage({ params }: { params: Promise<{ propertyId: string }> }) {
  const { propertyId } = await params;
  return <AuthFrame><ListingForm key={propertyId} propertyId={propertyId} /></AuthFrame>;
}
