import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";
import { SiteHeader } from "../../components/site-header";
import { ShareQuizButton } from "../../components/share-quiz-button";

export const instant = false;

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const UUID_PATTERN = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

type QuizPreview = {
  id: string;
  authorLabel: string | null;
  stem: string;
  options: Array<{ id: string; text: string }>;
  isDemo: boolean;
};

type QuizPageProps = { params: Promise<{ quizId: string }> };

const getPublicQuiz = cache(async (quizId: string): Promise<QuizPreview | null> => {
  if (!UUID_PATTERN.test(quizId)) return null;
  if (!API_BASE_URL) throw new Error("The quiz preview service is not configured.");
  const response = await fetch(`${API_BASE_URL}/quizzes/${quizId}`, { cache: "no-store" });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error("Could not load this quiz preview.");
  return (await response.json()) as QuizPreview;
});

export async function generateMetadata({ params }: QuizPageProps): Promise<Metadata> {
  const { quizId } = await params;
  const quiz = await getPublicQuiz(quizId);
  if (!quiz) {
    return {
      title: "Quiz unavailable | Social Quiz",
      robots: { index: false, follow: false },
    };
  }
  const title = `${quiz.authorLabel ?? "A learner"} shared a quiz | Social Quiz`;
  const description = quiz.stem.length > 160 ? `${quiz.stem.slice(0, 157)}...` : quiz.stem;
  return {
    title,
    description,
    openGraph: {
      title,
      description,
      type: "article",
      siteName: "Social Quiz",
    },
    twitter: { card: "summary", title, description },
  };
}

export default async function QuizPreviewPage({ params }: QuizPageProps) {
  const { quizId } = await params;
  const quiz = await getPublicQuiz(quizId);
  if (!quiz) notFound();

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page quiz-share-page" aria-labelledby="shared-quiz-title">
        <p className="eyebrow">{quiz.isDemo ? "SAMPLE QUESTION" : "SHARED QUIZ"}</p>
        <article className="question-card">
          {quiz.authorLabel ? <p className="creator-byline">By {quiz.authorLabel}</p> : null}
          <h1 id="shared-quiz-title">{quiz.stem}</h1>
          <ol aria-label="Answer options" className="share-answer-list">
            {quiz.options.map((option) => (
              <li key={option.id}>
                <span className="share-option-letter">{option.id.toUpperCase()}</span>
                <span>{option.text}</span>
              </li>
            ))}
          </ol>
          <p className="preview-note">
            This answer-safe preview does not include the correct answer or explanation.
          </p>
          <div className="quiz-share-actions">
            <Link className="quiz-practice-link" href={`/?quizId=${quiz.id}#practice`}>
              Try this quiz
            </Link>
            <ShareQuizButton quizId={quiz.id} stem={quiz.stem} />
          </div>
        </article>
        <p><Link className="text-link" href="/#practice">Explore the practice feed</Link></p>
      </section>
    </main>
  );
}
