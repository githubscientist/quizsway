from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import Topic, UserTopic

router = APIRouter(tags=["topics"])


class TopicResponse(BaseModel):
    id: UUID
    slug: str
    name: str


@router.get("/topics", response_model=list[TopicResponse])
def list_topics() -> list[TopicResponse]:
    with Session(get_engine(settings.database_url)) as session:
        topics = session.scalars(select(Topic).where(Topic.active.is_(True)).order_by(
            Topic.name, Topic.id
        )).all()
        return [TopicResponse(id=topic.id, slug=topic.slug, name=topic.name) for topic in topics]


@router.get("/me/topics", response_model=list[UUID])
def followed_topics(
    response: Response, firebase_user: dict = Depends(require_firebase_user),
) -> list[UUID]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        return list(session.scalars(select(UserTopic.topic_id).join(
            Topic, Topic.id == UserTopic.topic_id
        ).where(UserTopic.user_id == user.id, Topic.active.is_(True))).all())


@router.put("/topics/{topic_id}/follow", status_code=204)
def follow_topic(topic_id: UUID, firebase_user: dict = Depends(require_firebase_user)) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        topic = session.get(Topic, topic_id)
        if topic is None or not topic.active:
            raise HTTPException(status_code=404, detail="topic not found")
        if session.get(UserTopic, (user.id, topic_id)) is None:
            session.add(UserTopic(user_id=user.id, topic_id=topic_id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if session.get(UserTopic, (user.id, topic_id)) is None:
                    raise
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.delete("/topics/{topic_id}/follow", status_code=204)
def unfollow_topic(
    topic_id: UUID, firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        session.execute(delete(UserTopic).where(
            UserTopic.user_id == user.id, UserTopic.topic_id == topic_id
        ))
        session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})
