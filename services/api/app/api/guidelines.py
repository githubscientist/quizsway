from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.quizzes import active_user
from app.community_guidelines import COMMUNITY_GUIDELINES, GUIDELINES_VERSION
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user

router = APIRouter(tags=["community guidelines"])


class GuidelinesResponse(BaseModel):
    version: str
    guidelines: list[str]


class GuidelinesAcceptanceResponse(BaseModel):
    version: str
    accepted: bool


@router.get("/community-guidelines", response_model=GuidelinesResponse)
def community_guidelines() -> GuidelinesResponse:
    return GuidelinesResponse(version=GUIDELINES_VERSION, guidelines=COMMUNITY_GUIDELINES)


@router.get("/me/community-guidelines", response_model=GuidelinesAcceptanceResponse)
def guidelines_acceptance(
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> GuidelinesAcceptanceResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        return GuidelinesAcceptanceResponse(
            version=GUIDELINES_VERSION,
            accepted=user.community_guidelines_version == GUIDELINES_VERSION,
        )


@router.post("/me/community-guidelines/accept", status_code=204)
def accept_community_guidelines(
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        user.community_guidelines_version = GUIDELINES_VERSION
        session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})
