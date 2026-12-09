import { CreatorProfilePage } from "./creator-profile";

export const instant = false;

export default async function CreatorPage({
  params,
}: {
  params: Promise<{ creatorId: string }>;
}) {
  const { creatorId } = await params;
  return <CreatorProfilePage creatorId={creatorId} />;
}
