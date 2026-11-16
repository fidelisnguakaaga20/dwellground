import { AreaGuide, type Guide } from "@/features/area/public-areas";
import { publicFirstRead } from "@/lib/public-first-read";

export const dynamic = "force-dynamic";

export default async function AreaGuidePage({ params }: { params: Promise<{ areaId: string }> }) {
  const { areaId } = await params;
  const initial = await publicFirstRead<Guide>(`/areas/${encodeURIComponent(areaId)}?page=1`);
  return <AreaGuide key={areaId} areaId={areaId} initial={initial} />;
}
