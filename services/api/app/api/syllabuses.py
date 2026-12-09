from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.exams import visible_cycle
from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    QuestionExamMap,
    QuestionVersion,
    Quiz,
    QuizAttempt,
    SyllabusNode,
    SyllabusVersion,
)

router = APIRouter(tags=["exam practice"])


class NodeResponse(BaseModel):
    id: UUID
    code: str
    title: str
    children: list["NodeResponse"]


class SyllabusResponse(BaseModel):
    id: UUID
    versionNumber: int
    scope: str
    isComplete: bool
    sourceUrl: str
    verifiedAt: datetime
    nodes: list[NodeResponse]


class NodeProgress(BaseModel):
    nodeId: UUID
    title: str
    mappedQuestions: int
    firstAttempts: int
    correct: int
    accuracyPercent: Optional[float]


class ExamDashboard(BaseModel):
    syllabusVersionId: UUID
    scope: str
    isComplete: bool
    eligibleTopics: int
    coveredTopics: int
    firstAttempts: int
    correct: int
    accuracyPercent: Optional[float]
    asOf: datetime
    topics: list[NodeProgress]


def current_syllabus(
    session: Session, cycle_id: UUID
) -> tuple[SyllabusVersion, list[SyllabusNode]]:
    visible_cycle(session, cycle_id)
    version = session.scalar(select(SyllabusVersion).where(
        SyllabusVersion.cycle_id == cycle_id,
        SyllabusVersion.is_current.is_(True),
        SyllabusVersion.review_state == "APPROVED",
    ))
    if version is None:
        raise HTTPException(status_code=404, detail="reviewed syllabus not available")
    nodes = list(session.scalars(select(SyllabusNode).where(
        SyllabusNode.version_id == version.id
    ).order_by(SyllabusNode.position, SyllabusNode.code)).all())
    parents = {node.id: node.parent_id for node in nodes}
    for node in nodes:
        seen = set()
        current: Optional[UUID] = node.id
        while current is not None:
            if current in seen or current not in parents:
                raise ValueError("Syllabus nodes must form a tree within the same version")
            seen.add(current)
            current = parents[current]
    return version, nodes


def leaf_ids(nodes: list[SyllabusNode], node_id: Optional[UUID] = None) -> set[UUID]:
    by_id = {node.id: node for node in nodes}
    if node_id is not None and node_id not in by_id:
        raise HTTPException(status_code=404, detail="syllabus topic not found")
    parents = {node.parent_id for node in nodes if node.parent_id is not None}
    leaves = set(by_id) - parents
    if node_id is None:
        return leaves
    selected = {node_id}
    while True:
        expanded = selected | {node.id for node in nodes if node.parent_id in selected}
        if expanded == selected:
            return leaves & selected
        selected = expanded


@router.get("/exam-cycles/{cycle_id}/syllabus", response_model=SyllabusResponse)
def syllabus(cycle_id: UUID) -> SyllabusResponse:
    with Session(get_engine(settings.database_url)) as session:
        version, nodes = current_syllabus(session, cycle_id)
        if version.source_url is None or version.verified_at is None:
            raise ValueError("A published syllabus must have a verified source")
        responses = {
            node.id: NodeResponse(id=node.id, code=node.code, title=node.title, children=[])
            for node in nodes
        }
        roots = []
        for node in nodes:
            if node.parent_id is None:
                roots.append(responses[node.id])
            else:
                responses[node.parent_id].children.append(responses[node.id])
        return SyllabusResponse(
            id=version.id, versionNumber=version.version_number, scope=version.scope,
            isComplete=version.is_complete, sourceUrl=version.source_url,
            verifiedAt=version.verified_at, nodes=roots,
        )


@router.get("/me/exams/{cycle_id}/dashboard", response_model=ExamDashboard)
def exam_dashboard(
    cycle_id: UUID, response: Response, firebase_user: dict = Depends(require_firebase_user)
) -> ExamDashboard:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        version, nodes = current_syllabus(session, cycle_id)
        leaves = leaf_ids(nodes)
        mappings = session.execute(
            select(QuestionExamMap.node_id, QuestionVersion.id, QuestionVersion.question_id)
            .join(QuestionVersion, QuestionExamMap.question_version_id == QuestionVersion.id)
            .join(Quiz, Quiz.question_version_id == QuestionVersion.id)
            .where(
                QuestionExamMap.node_id.in_(leaves),
                QuestionExamMap.review_state == "APPROVED",
                QuestionVersion.status == "APPROVED",
                QuestionVersion.reviewed_by.is_not(None),
                QuestionVersion.approved_at.is_not(None),
                Quiz.visibility == "PUBLIC", Quiz.lifecycle == "PUBLISHED",
            ).distinct()
        ).all()
        version_ids = {row[1] for row in mappings}
        attempts = {
            attempt.question_version_id: attempt
            for attempt in session.scalars(select(QuizAttempt).where(
                QuizAttempt.user_id == user.id,
                QuizAttempt.question_version_id.in_(version_ids),
                QuizAttempt.status == "GRADED",
            )).all()
        }
        topics = []
        for node in nodes:
            if node.id not in leaves:
                continue
            node_rows = [row for row in mappings if row[0] == node.id]
            node_attempts = {row[1]: attempts[row[1]] for row in node_rows if row[1] in attempts}
            total = len(node_attempts)
            correct = sum(attempt.is_correct for attempt in node_attempts.values())
            topics.append(NodeProgress(
                nodeId=node.id, title=node.title,
                mappedQuestions=len({row[2] for row in node_rows}),
                firstAttempts=total, correct=correct,
                accuracyPercent=round(correct * 100 / total, 1) if total else None,
            ))
        total = len(attempts)
        correct = sum(attempt.is_correct for attempt in attempts.values())
        return ExamDashboard(
            syllabusVersionId=version.id, scope=version.scope, isComplete=version.is_complete,
            eligibleTopics=len(topics),
            coveredTopics=sum(topic.firstAttempts > 0 for topic in topics),
            firstAttempts=total, correct=correct,
            accuracyPercent=round(correct * 100 / total, 1) if total else None,
            asOf=datetime.now(timezone.utc), topics=topics,
        )
