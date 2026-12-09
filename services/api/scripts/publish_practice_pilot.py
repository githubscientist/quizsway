"""Publish the explicitly reviewed, two-topic pilot into a local development database."""

import argparse
import hashlib
import uuid
from datetime import datetime, timezone
from urllib.request import urlopen

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_engine
from app.models import (
    ExamCycle,
    ExamTrack,
    Question,
    QuestionAnswerKey,
    QuestionExamMap,
    QuestionReference,
    QuestionVersion,
    Quiz,
    SyllabusNode,
    SyllabusVersion,
    User,
)

NAMESPACE = uuid.UUID("8549c1bb-57b5-4350-8d85-c3cb75fbc166")
SOURCES = (
    (
        "ugc-net", "2026-december-english",
        "https://ugcnetonline.in/showPdf.php?p1=NTA_All_R_Syllabus/00-Paper-I/Paper-I_English.pdf",
        "222d54ea40dbbed7c695ef33ddd0d8b02517d7b5ff5ef5b3b415d9cd938dd919",
    ),
    (
        "tnpsc-group-iv", "2027",
        "https://tnpsc.gov.in/static_pdf/syllabus/496_Group%20IV%20Syllabus.pdf",
        "008ac6642f408c4439d1c436fa8db43d145a03f99eb92d613cb39bb776dd9192",
    ),
)
QUESTIONS = (
    (
        "percentages",
        "A book costs ₹240 before a 25% discount. What is the price after the discount?",
        ("₹160", "₹170", "₹180", "₹190"), "c",
        "25% of ₹240 is ₹60, so the discounted price is ₹180.",
    ),
    (
        "number-series", "Which number comes next: 4, 7, 10, 13?",
        ("15", "16", "17", "18"), "b",
        "Each number increases by 3, so the next number is 16.",
    ),
)


def verify_sources() -> dict[str, datetime]:
    checked = {}
    for slug, _, url, expected_hash in SOURCES:
        with urlopen(url, timeout=30) as response:
            data = response.read(5_000_001)
        if len(data) > 5_000_000 or not data.startswith(b"%PDF-"):
            raise ValueError(f"Unexpected syllabus document for {slug}")
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise ValueError(f"Official syllabus for {slug} changed; a new review is required")
        checked[slug] = datetime.now(timezone.utc)
    return checked


def publish(reviewer_id: uuid.UUID) -> None:
    checked = verify_sources()
    reviewed_at = datetime.now(timezone.utc)
    with Session(get_engine(settings.database_url)) as session:
        reviewer = session.get(User, reviewer_id)
        if reviewer is None or reviewer.state != "ACTIVE":
            raise ValueError("The reviewer must be an active, authenticated local user")
        cycles = {}
        for slug, key, _, _ in SOURCES:
            cycle = session.scalar(
                select(ExamCycle).join(ExamTrack, ExamCycle.track_id == ExamTrack.id).where(
                    ExamTrack.slug == slug, ExamTrack.status == "PUBLISHED",
                    ExamCycle.cycle_key == key, ExamCycle.review_state == "APPROVED",
                )
            )
            if cycle is None:
                raise ValueError(f"The reviewed pilot cycle for {slug} is missing")
            if session.scalar(select(SyllabusVersion.id).where(
                SyllabusVersion.cycle_id == cycle.id
            )) is not None:
                raise ValueError(f"A syllabus already exists for {slug}; do not overwrite it")
            cycles[slug] = cycle
        question_ids = {code: uuid.uuid5(NAMESPACE, f"{code}-question") for code, *_ in QUESTIONS}
        if any(
            session.get(Question, question_id) is not None for question_id in question_ids.values()
        ):
            raise ValueError("A pilot question already exists; do not overwrite it")

        versions = {}
        for code, stem, choices, answer, explanation in QUESTIONS:
            version_id = uuid.uuid5(NAMESPACE, f"{code}-v1")
            options = [{"id": chr(ord("a") + index), "text": text}
                       for index, text in enumerate(choices)]
            version = QuestionVersion(
                id=version_id, question_id=question_ids[code], version_number=1,
                question_type="SINGLE_CHOICE", language="en", stem=stem, options=options,
                difficulty="EASY", status="APPROVED", explanation=explanation,
                content_hash=hashlib.sha256(f"{stem}:{options}".encode()).hexdigest(),
                approved_at=reviewed_at, reviewed_by=reviewer.id,
            )
            session.add(Question(id=question_ids[code]))
            session.add(version)
            session.flush()
            session.add(QuestionAnswerKey(
                question_version_id=version_id, answer_data={"option_ids": [answer]}
            ))
            session.add(Quiz(
                id=uuid.uuid5(NAMESPACE, f"{code}-quiz"), lifecycle="PUBLISHED",
                visibility="PUBLIC", question_version_id=version_id,
            ))
            for slug, _, url, _ in SOURCES:
                session.add(QuestionReference(
                    question_version_id=version_id, title=f"{slug} official syllabus",
                    source_url=url, accessed_on=checked[slug].date(),
                ))
            versions[code] = version
        for slug, _, url, digest in SOURCES:
            syllabus = SyllabusVersion(
                id=uuid.uuid5(NAMESPACE, f"{slug}-syllabus-v1"),
                cycle_id=cycles[slug].id, version_number=1,
                scope="Two-topic pilot: percentages and number series", is_complete=False,
                is_current=True, review_state="APPROVED", source_url=url, source_sha256=digest,
                verified_at=checked[slug], reviewed_by=reviewer.id, reviewed_at=reviewed_at,
            )
            session.add(syllabus)
            session.flush()
            for position, (code, title) in enumerate((
                ("percentages", "Percentages"), ("number-series", "Number series")
            )):
                node = SyllabusNode(
                    id=uuid.uuid5(NAMESPACE, f"{slug}-{code}"), version_id=syllabus.id,
                    code=code, title=title, position=position,
                )
                session.add(node)
                session.flush()
                session.add(QuestionExamMap(
                    question_version_id=versions[code].id, node_id=node.id,
                    review_state="APPROVED", reviewed_by=reviewer.id, reviewed_at=reviewed_at,
                ))
        session.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewer-id", required=True, type=uuid.UUID)
    parser.add_argument("--confirm-reviewed", action="store_true", required=True)
    arguments = parser.parse_args()
    publish(arguments.reviewer_id)
