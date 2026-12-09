"""Add development topics and map the known sample and reviewed pilot questions."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_engine
from app.models import QuestionTopic, QuestionVersion, Topic
from scripts.publish_practice_pilot import NAMESPACE as PILOT_NAMESPACE
from scripts.seed import DEMO_QUESTIONS

TOPICS = (
    ("percentages", "Percentages", (DEMO_QUESTIONS[1][1],
                                    uuid.uuid5(PILOT_NAMESPACE, "percentages-v1"))),
    ("number-series", "Number series", (DEMO_QUESTIONS[2][1],
                                        uuid.uuid5(PILOT_NAMESPACE, "number-series-v1"))),
    ("number-theory", "Number theory", (DEMO_QUESTIONS[0][1],)),
    ("probability", "Probability", (DEMO_QUESTIONS[3][1],)),
)


def seed() -> None:
    with Session(get_engine(settings.database_url)) as session:
        for slug, name, version_ids in TOPICS:
            topic = session.scalar(select(Topic).where(Topic.slug == slug))
            if topic is None:
                topic = Topic(slug=slug, name=name, active=True)
                session.add(topic)
                session.flush()
            for version_id in version_ids:
                if (session.get(QuestionVersion, version_id) is not None
                        and session.get(QuestionTopic, (version_id, topic.id)) is None):
                    session.add(QuestionTopic(question_version_id=version_id, topic_id=topic.id))
        session.commit()


if __name__ == "__main__":
    seed()
