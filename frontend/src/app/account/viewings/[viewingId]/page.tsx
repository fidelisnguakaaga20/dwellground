import { AuthFrame } from "@/features/auth/auth-frame";
import { ViewingPage } from "@/features/listing/viewings";

export const dynamic = "force-dynamic";

export default async function ViewingDetailPage({ params }: { params: Promise<{ viewingId: string }> }) {
  const { viewingId } = await params;
  return <AuthFrame><ViewingPage viewingId={viewingId} /></AuthFrame>;
}
