from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user, public_question_condition
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import QuestionVersion, Quiz, User, UserFollow
from app.safety import ensure_users_not_blocked

router = APIRouter(tags=["creators"])


class CreatorProfileResponse(BaseModel):
    id: UUID
    displayName: str
    quizCount: int
    followerCount: int


class CreatorFollowResponse(BaseModel):
    following: bool
    followerCount: int


def creator_follower_count(session: Session, creator_id: UUID) -> int:
    count = session.scalar(
        select(func.count())
        .select_from(UserFollow)
        .join(User, User.id == UserFollow.follower_id)
        .where(UserFollow.followed_id == creator_id, User.state == "ACTIVE")
    )
    return count or 0


def creator_profile(session: Session, user: User) -> CreatorProfileResponse:
    quiz_count = session.scalar(
        select(func.count())
        .select_from(Quiz)
        .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
        .where(Quiz.author_id == user.id, public_question_condition())
    )
    return CreatorProfileResponse(
        id=user.id,
        displayName=f"Learner-{user.id.hex[:6]}",
        quizCount=quiz_count or 0,
        followerCount=creator_follower_count(session, user.id),
    )


@router.get("/users/{creator_id}", response_model=CreatorProfileResponse)
def get_creator_profile(creator_id: UUID) -> CreatorProfileResponse:
    with Session(get_engine(settings.database_url)) as session:
        creator = session.get(User, creator_id)
        if creator is None or creator.state != "ACTIVE":
            raise HTTPException(status_code=404, detail="creator not found")
        return creator_profile(session, creator)


@router.get("/me/creators", response_model=list[UUID])
def followed_creators(
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> list[UUID]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        return list(
            session.scalars(
                select(UserFollow.followed_id)
                .join(User, User.id == UserFollow.followed_id)
                .where(UserFollow.follower_id == user.id, User.state == "ACTIVE")
                .order_by(UserFollow.created_at, UserFollow.followed_id)
            ).all()
        )


@router.put("/users/{creator_id}/follow", response_model=CreatorFollowResponse)
def follow_creator(
    creator_id: UUID,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorFollowResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        if creator_id == user.id:
            raise HTTPException(status_code=400, detail="cannot follow yourself")
        creator = session.get(User, creator_id)
        if creator is None or creator.state != "ACTIVE":
            raise HTTPException(status_code=404, detail="creator not found")
        ensure_users_not_blocked(session, user.id, creator.id)
        if session.get(UserFollow, (user.id, creator.id)) is None:
            session.add(UserFollow(follower_id=user.id, followed_id=creator.id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if session.get(UserFollow, (user.id, creator.id)) is None:
                    raise
        return CreatorFollowResponse(
            following=True,
            followerCount=creator_follower_count(session, creator.id),
        )


@router.delete("/users/{creator_id}/follow", response_model=CreatorFollowResponse)
def unfollow_creator(
    creator_id: UUID,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorFollowResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        follow = session.get(UserFollow, (user.id, creator_id))
        if follow is not None:
            session.delete(follow)
            session.commit()
        return CreatorFollowResponse(
            following=False,
            followerCount=creator_follower_count(session, creator_id),
        )
