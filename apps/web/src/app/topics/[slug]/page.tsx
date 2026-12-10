import { PracticeHome } from "../../components/practice-home";

export const instant = false;

export default async function TopicPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <PracticeHome key={slug} topicSlug={slug} />;
}
