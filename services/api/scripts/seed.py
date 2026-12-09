import hashlib
import uuid

from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_engine
from app.models import Question, QuestionAnswerKey, QuestionVersion, Quiz

FIXTURE_NAMESPACE = uuid.UUID("faef84e4-7e6a-4b6d-8059-45cb5f9a728d")
QUESTION_ID = uuid.uuid5(FIXTURE_NAMESPACE, "demo-prime-number-question")
VERSION_ID = uuid.uuid5(FIXTURE_NAMESPACE, "demo-prime-number-question-v1")
QUIZ_ID = uuid.uuid5(FIXTURE_NAMESPACE, "demo-prime-number-quiz")

DEMO_QUESTIONS = [
    (
        QUESTION_ID, VERSION_ID, QUIZ_ID,
        "Which of these numbers is prime?",
        ["2", "4", "9", "15"], "a",
        "A prime number has exactly two positive divisors.",
    ),
    (
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-percentage-question"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-percentage-question-v1"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-percentage-quiz"),
        "What is 15% of 200?",
        ["15", "30", "45", "60"], "b",
        "Ten percent of 200 is 20 and five percent is 10, making 30.",
    ),
    (
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-sequence-question"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-sequence-question-v1"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-sequence-quiz"),
        "What is the next number in the sequence 3, 6, 9, 12?",
        ["13", "14", "15", "16"], "c",
        "The sequence increases by three each time.",
    ),
    (
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-probability-question"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-probability-question-v1"),
        uuid.uuid5(FIXTURE_NAMESPACE, "demo-probability-quiz"),
        "A fair coin is tossed once. What is the probability of heads?",
        ["One quarter", "One half", "Three quarters", "One"], "b",
        "A fair coin has two equally likely outcomes, one of which is heads.",
    ),
]


def seed() -> None:
    with Session(get_engine(settings.database_url)) as session:
        for question_id, version_id, quiz_id, stem, choices, answer, explanation in DEMO_QUESTIONS:
            question = session.get(Question, question_id)
            if question is None:
                options = [
                    {"id": chr(ord("a") + index), "text": text}
                    for index, text in enumerate(choices)
                ]
                content_hash = hashlib.sha256(f"{stem}:{options}".encode()).hexdigest()
                session.add(Question(
                    id=question_id,
                    versions=[QuestionVersion(
                        id=version_id,
                        version_number=1,
                        question_type="SINGLE_CHOICE",
                        language="en",
                        stem=stem,
                        options=options,
                        difficulty="EASY",
                        status="DEMO",
                        explanation=explanation,
                        content_hash=content_hash,
                        answer_key=QuestionAnswerKey(answer_data={"option_ids": [answer]}),
                    )],
                ))
                session.flush()
            elif session.get(QuestionVersion, version_id) is None:
                raise ValueError(f"Demo question {question_id} is missing its expected version")
            if session.get(Quiz, quiz_id) is None:
                session.add(Quiz(
                    id=quiz_id,
                    lifecycle="DEMO",
                    visibility="PUBLIC",
                    question_version_id=version_id,
                ))
        session.commit()


if __name__ == "__main__":
    seed()
