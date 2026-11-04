import { AuthFrame } from "@/features/auth/auth-frame";
import { SavedListings } from "@/features/listing/saved-listings";

export const dynamic = "force-dynamic";

export default function SavedListingsPage() {
  return <AuthFrame><SavedListings /></AuthFrame>;
}
