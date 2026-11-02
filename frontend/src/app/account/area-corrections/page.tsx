import { AuthFrame } from "@/features/auth/auth-frame";
import { CorrectionView } from "@/features/area/correction-view";

export const dynamic = "force-dynamic";

export default async function AreaCorrectionsPage({ searchParams }: { searchParams: Promise<{ note?: string | string[] }> }) {
  const { note } = await searchParams;
  return <AuthFrame><CorrectionView note={typeof note === "string" ? note : null} /></AuthFrame>;
}
