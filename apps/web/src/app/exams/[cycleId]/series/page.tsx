import { SeriesCatalogue } from "./series-catalogue";

export const instant = false;

export default async function SeriesPage({ params }: { params: Promise<{ cycleId: string }> }) {
  const { cycleId } = await params;
  return <SeriesCatalogue key={cycleId} cycleId={cycleId} />;
}
