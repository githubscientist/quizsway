import { SeriesDetail } from "./series-detail";

export const instant = false;

export default async function SeriesPage({ params }: { params: Promise<{ seriesId: string }> }) {
  const { seriesId } = await params;
  return <SeriesDetail key={seriesId} seriesId={seriesId} />;
}
