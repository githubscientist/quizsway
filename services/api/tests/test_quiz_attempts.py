import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import comments, timed_mocks
from app.api.feed import optional_firebase_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import get_firebase_app, require_firebase_user
from app.main import app
from app.models import (
    Base,
    ContentReport,
    ExamAuthority,
    ExamCycle,
    ExamCycleNoticeHistory,
    ExamTrack,
    Question,
    QuestionAnswerKey,
    QuestionExamMap,
    QuestionReference,
    QuestionTopic,
    QuestionVersion,
    Quiz,
    QuizBookmark,
    QuizComment,
    QuizCommentEdit,
    QuizLike,
    SyllabusNode,
    SyllabusVersion,
    TimedMockAttempt,
    Topic,
    User,
    UserBlock,
    UserExamGoal,
    UserFollow,
)
from scripts import publish_practice_pilot
from scripts.seed import DEMO_QUESTIONS, QUIZ_ID, VERSION_ID, seed
from scripts.seed_exam_tracks import PILOT_TRACKS
from scripts.seed_exam_tracks import seed as seed_exam_tracks
from scripts.seed_social_topics import seed as seed_social_topics


@pytest.fixture
def quiz_client(monkeypatch, tmp_path):
    database_url = os.environ.get("QUIZ_TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'quiz.db'}")
    monkeypatch.setattr(settings, "database_url", database_url)
    engine = get_engine(database_url)
    if "QUIZ_TEST_DATABASE_URL" in os.environ and inspect(engine).get_table_names():
        raise ValueError("QUIZ_TEST_DATABASE_URL must point to an empty dedicated test database")
    Base.metadata.create_all(engine)
    question_id, version_id, quiz_id = (uuid.uuid4() for _ in range(3))
    with Session(engine) as session:
        question = Question(id=question_id)
        version = QuestionVersion(
            id=version_id,
            question_id=question_id,
            version_number=1,
            question_type="SINGLE_CHOICE",
            language="en",
            stem="Example question?",
            options=[{"id": "a", "text": "One"}, {"id": "b", "text": "Two"}],
            status="APPROVED",
            content_hash="test",
            explanation="Example explanation.",
        )
        session.add_all([question, version])
        session.flush()
        session.add_all([
            QuestionAnswerKey(question_version_id=version_id, answer_data={"option_ids": ["a"]}),
            Quiz(id=quiz_id, lifecycle="PUBLISHED", visibility="PUBLIC",
                 question_version_id=version_id),
            User(firebase_uid="test-user", handle_normalized="test-user", state="ACTIVE"),
        ])
        session.commit()
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    with TestClient(app) as client:
        yield client, quiz_id, version_id
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()
    get_engine.cache_clear()


def test_public_quiz_is_linked_and_does_not_expose_answers(quiz_client):
    client, quiz_id, _ = quiz_client
    response = client.get(f"/v1/quizzes/{quiz_id}")
    assert response.status_code == 200
    assert response.json()["stem"] == "Example question?"
    assert "explanation" not in response.json()
    assert "answer" not in str(response.json()).lower()
    assert client.get(f"/v1/quizzes/{uuid.uuid4()}").status_code == 404


def test_feed_can_target_one_public_quiz_for_sharing(quiz_client):
    client, public_quiz_id, version_id = quiz_client
    private_quiz_id = uuid.uuid4()
    with Session(get_engine(settings.database_url)) as session:
        author = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        session.add(Quiz(
            id=private_quiz_id,
            author_id=author.id,
            lifecycle="DRAFT",
            visibility="PRIVATE",
            question_version_id=version_id,
        ))
        session.commit()

    response = client.get("/v1/feed", params={"quizId": str(public_quiz_id)})
    assert response.status_code == 200
    assert [item["quiz"]["id"] for item in response.json()["items"]] == [
        str(public_quiz_id)
    ]
    assert response.json()["nextCursor"] is None
    assert client.get(
        "/v1/feed", params={"quizId": str(private_quiz_id)}
    ).json()["items"] == []
    assert client.get(
        "/v1/feed", params={"quizId": str(uuid.uuid4())}
    ).json()["items"] == []


def test_quiz_likes_are_private_idempotent_and_counted(quiz_client):
    client, quiz_id, _ = quiz_client
    anonymous = client.get("/v1/feed").json()["items"][0]
    assert anonymous["likeCount"] == 0
    assert anonymous["likedByMe"] is False
    app.dependency_overrides.pop(require_firebase_user)
    assert client.put(f"/v1/quizzes/{quiz_id}/like").status_code == 401
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}

    liked = client.put(f"/v1/quizzes/{quiz_id}/like")
    assert liked.status_code == 200
    assert liked.headers["cache-control"] == "private, no-store"
    assert liked.json() == {"liked": True, "likeCount": 1}
    assert client.put(f"/v1/quizzes/{quiz_id}/like").json() == {
        "liked": True, "likeCount": 1,
    }
    assert client.get("/v1/feed").json()["items"][0]["likedByMe"] is True

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/feed").json()["items"][0]["likedByMe"] is False
    assert client.put(f"/v1/quizzes/{quiz_id}/like").json() == {
        "liked": True, "likeCount": 2,
    }

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    unliked = client.delete(f"/v1/quizzes/{quiz_id}/like")
    assert unliked.status_code == 200
    assert unliked.headers["cache-control"] == "private, no-store"
    assert unliked.json() == {"liked": False, "likeCount": 1}
    assert client.delete(f"/v1/quizzes/{quiz_id}/like").json() == {
        "liked": False, "likeCount": 1,
    }

    with Session(get_engine(settings.database_url)) as session:
        assert session.query(QuizLike).count() == 1
    assert client.put(f"/v1/quizzes/{uuid.uuid4()}/like").status_code == 404


def test_bookmarks_are_private_idempotent_paginated_and_answer_safe(quiz_client):
    client, quiz_id, _ = quiz_client
    app.dependency_overrides.pop(require_firebase_user)
    assert client.get("/v1/me/bookmarks").status_code == 401
    assert client.put(f"/v1/quizzes/{quiz_id}/bookmark").status_code == 401
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}

    second_question_id, second_version_id, second_quiz_id = (
        uuid.uuid4() for _ in range(3)
    )
    with Session(get_engine(settings.database_url)) as session:
        session.add(Question(id=second_question_id))
        session.add(QuestionVersion(
            id=second_version_id,
            question_id=second_question_id,
            version_number=1,
            question_type="SINGLE_CHOICE",
            language="en",
            stem="Second saved question?",
            options=[{"id": "a", "text": "Alpha"}, {"id": "b", "text": "Beta"}],
            status="APPROVED",
            content_hash="second-test",
            explanation="Second private explanation.",
        ))
        session.flush()
        session.add(Quiz(
            id=second_quiz_id, lifecycle="PUBLISHED", visibility="PUBLIC",
            question_version_id=second_version_id,
        ))
        session.commit()

    saved = client.put(f"/v1/quizzes/{quiz_id}/bookmark")
    assert saved.status_code == 200
    assert saved.headers["cache-control"] == "private, no-store"
    assert saved.json() == {"bookmarked": True}
    assert client.put(f"/v1/quizzes/{quiz_id}/bookmark").json() == {
        "bookmarked": True,
    }
    assert client.put(f"/v1/quizzes/{second_quiz_id}/bookmark").json() == {
        "bookmarked": True,
    }

    first_page = client.get("/v1/me/bookmarks?limit=1")
    assert first_page.status_code == 200
    assert first_page.headers["cache-control"] == "private, no-store"
    assert len(first_page.json()["items"]) == 1
    assert first_page.json()["nextCursor"]
    second_page = client.get(
        f"/v1/me/bookmarks?limit=1&cursor={first_page.json()['nextCursor']}"
    )
    pages = first_page.json()["items"] + second_page.json()["items"]
    assert {item["quiz"]["id"] for item in pages} == {
        str(quiz_id), str(second_quiz_id),
    }
    assert len({item["bookmarkId"] for item in pages}) == 2
    saved_text = first_page.text + second_page.text
    assert "explanation" not in saved_text.lower()
    assert "private explanation" not in saved_text.lower()
    assert "correct" not in saved_text.lower()
    feed_items = {
        item["quiz"]["id"]: item for item in client.get("/v1/feed").json()["items"]
    }
    assert feed_items[str(quiz_id)]["bookmarkedByMe"] is True

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/bookmarks").json()["items"] == []
    assert all(not item["bookmarkedByMe"] for item in client.get("/v1/feed").json()["items"])

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    removed = client.delete(f"/v1/quizzes/{quiz_id}/bookmark")
    assert removed.status_code == 200
    assert removed.json() == {"bookmarked": False}
    assert client.delete(f"/v1/quizzes/{quiz_id}/bookmark").json() == {
        "bookmarked": False,
    }
    feed_items = {
        item["quiz"]["id"]: item for item in client.get("/v1/feed").json()["items"]
    }
    assert feed_items[str(quiz_id)]["bookmarkedByMe"] is False
    assert client.get("/v1/me/bookmarks").json()["items"][0]["quiz"]["id"] == str(
        second_quiz_id
    )
    assert client.get("/v1/me/bookmarks?cursor=invalid").status_code == 400
    assert client.put(f"/v1/quizzes/{uuid.uuid4()}/bookmark").status_code == 404

    with Session(get_engine(settings.database_url)) as session:
        assert session.query(QuizBookmark).count() == 1


def test_comments_require_attempt_and_guidelines_and_keep_one_reply_level(quiz_client):
    client, quiz_id, version_id = quiz_client
    assert client.get(f"/v1/quizzes/{quiz_id}/comments/count").json() == {"count": 0}
    assert client.get(f"/v1/quizzes/{quiz_id}/comments").status_code == 403
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "Attempt first.",
    }).status_code == 403
    quiz_report = client.post("/v1/reports", json={
        "targetType": "QUIZ", "targetId": str(quiz_id), "reason": "OTHER",
    })
    assert quiz_report.status_code == 201
    assert client.post("/v1/reports", json={
        "targetType": "QUIZ", "targetId": str(quiz_id), "reason": "SPAM",
    }).json()["id"] == quiz_report.json()["id"]

    attempt = client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id),
        "optionId": "a",
        "idempotencyKey": "comment-gate-attempt",
    })
    assert attempt.status_code == 200
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "Accept the guidelines first.",
    }).status_code == 403
    guidelines = client.get("/v1/community-guidelines")
    assert guidelines.status_code == 200
    assert guidelines.json()["guidelines"]
    assert client.get("/v1/me/community-guidelines").json()["accepted"] is False
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    assert client.get("/v1/me/community-guidelines").json()["accepted"] is True

    root = client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "<script>alert(1)</script>",
    })
    assert root.status_code == 201
    assert root.json()["authorLabel"].startswith("Learner-")
    reply = client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "Helpful reply.", "parentId": root.json()["id"],
    })
    assert reply.status_code == 201
    feed_item = client.get("/v1/feed").json()["items"][0]
    assert feed_item["commentCount"] == 2
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "No third level.", "parentId": reply.json()["id"],
    }).status_code == 422

    first_page = client.get(f"/v1/quizzes/{quiz_id}/comments?limit=1")
    assert first_page.status_code == 200
    assert first_page.headers["cache-control"] == "private, no-store"
    assert first_page.json()["items"][0]["body"] == "<script>alert(1)</script>"
    assert first_page.json()["nextCursor"]
    next_page = client.get(
        f"/v1/quizzes/{quiz_id}/comments?limit=1&cursor={first_page.json()['nextCursor']}"
    )
    assert next_page.json()["items"][0]["body"] == "Helpful reply."
    assert "answer_data" not in first_page.text
    assert "Example explanation." not in first_page.text

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.patch(f"/v1/comments/{root.json()['id']}", json={
        "body": "Not the author.",
    }).status_code == 403
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}

    edited = client.patch(f"/v1/comments/{root.json()['id']}", json={
        "body": "Updated comment.",
    })
    assert edited.status_code == 200
    assert edited.json()["body"] == "Updated comment."
    assert edited.json()["editRevision"] == 1
    assert client.delete(f"/v1/comments/{reply.json()['id']}").status_code == 204
    comments = client.get(f"/v1/quizzes/{quiz_id}/comments").json()["items"]
    deleted_reply = next(item for item in comments if item["id"] == reply.json()["id"])
    assert deleted_reply["status"] == "DELETED"
    assert deleted_reply["body"] is None
    assert client.get("/v1/feed").json()["items"][0]["commentCount"] == 1
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(QuizCommentEdit).count() == 1


def test_comment_reports_blocks_and_moderation(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id),
        "optionId": "a",
        "idempotencyKey": "comment-safety-test",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    assert client.get("/v1/admin/reports").status_code == 403
    first_payload = {"body": "First learner comment.", "idempotencyKey": str(uuid.uuid4())}
    first = client.post(f"/v1/quizzes/{quiz_id}/comments", json=first_payload).json()

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    report = client.post("/v1/reports", json={
        "targetType": "COMMENT", "targetId": str(first["id"]), "reason": "ABUSE",
    })
    assert report.status_code == 201
    assert client.post("/v1/reports", json={
        "targetType": "COMMENT", "targetId": str(first["id"]), "reason": "SPAM",
    }).json()["id"] == report.json()["id"]
    assert client.get(f"/v1/quizzes/{quiz_id}/comments").status_code == 403
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id),
        "optionId": "a",
        "idempotencyKey": "other-comment-safety-test",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    second = client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "Second learner comment.",
    }).json()

    first_author = uuid.UUID(first["authorId"])
    assert client.put(f"/v1/users/{first_author}/block").status_code == 204
    assert client.put(f"/v1/users/{first_author}/block").status_code == 204
    assert client.get("/v1/me/blocks").json() == [str(first_author)]
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(UserBlock).count() == 1
    visible = client.get(f"/v1/quizzes/{quiz_id}/comments").json()["items"]
    assert [item["id"] for item in visible] == [second["id"]]
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json={
        "body": "Reply to blocked author.", "parentId": first["id"],
    }).status_code == 403
    assert client.delete(f"/v1/users/{first_author}/block").status_code == 204
    assert len(client.get(f"/v1/quizzes/{quiz_id}/comments").json()["items"]) == 2
    assert client.put(f"/v1/users/{uuid.UUID(second['authorId'])}/block").status_code == 400

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    assert client.patch(f"/v1/comments/{first['id']}", json={
        "body": "Edited after the report was submitted.",
    }).status_code == 200
    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    reports = client.get("/v1/admin/reports")
    assert reports.status_code == 200
    comment_report = next(
        item for item in reports.json() if item["targetId"] == str(first["id"])
    )
    assert comment_report["targetBody"] == "First learner comment."
    assert client.post(f"/v1/admin/comments/{first['id']}/remove", json={
        "reason": "   ",
    }).status_code == 422
    assert client.post(f"/v1/admin/comments/{first['id']}/remove", json={
        "reason": "Confirmed policy violation.",
    }).status_code == 204
    assert client.post(f"/v1/admin/reports/{comment_report['id']}/resolve").status_code == 204
    assert client.get("/v1/admin/reports").json() == []
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(ContentReport).count() == 1
        report_record = session.query(ContentReport).one()
        assert report_record.target_snapshot == "First learner comment."
        removed = session.get(QuizComment, first["id"])
        assert removed.status == "REMOVED"
        assert removed.request_hash is None
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json=first_payload).status_code == 409


def test_comment_creation_limit_counts_deleted_comments_and_expires(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_LIMIT", 2)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-limit-test",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    path = f"/v1/quizzes/{quiz_id}/comments"
    first = client.post(path, json={"body": "One"})
    assert first.status_code == 201
    assert client.delete(f"/v1/comments/{first.json()['id']}").status_code == 204
    assert client.post(path, json={"body": "Two"}).status_code == 201
    limited = client.post(path, json={"body": "Three"})
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 600
    assert limited.headers["cache-control"] == "private, no-store"
    assert "Too many comments" in limited.json()["detail"]
    with Session(get_engine(settings.database_url)) as session:
        for comment in session.scalars(select(QuizComment)).all():
            comment.created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        session.commit()
    assert client.post(path, json={"body": "After expiry"}).status_code == 201


def test_comment_edit_limit_counts_across_comments_and_allows_unchanged_retry(quiz_client):
    client, quiz_id, version_id = quiz_client
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-edit-limit",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    path = f"/v1/quizzes/{quiz_id}/comments"
    first = client.post(path, json={"body": "First"}).json()["id"]
    second = client.post(path, json={"body": "Second"}).json()["id"]
    for i in range(10):
        comment_id = first if i < 5 else second
        edited = client.patch(f"/v1/comments/{comment_id}", json={"body": f"Edit {i}"})
        assert edited.status_code == 200
    assert client.delete(f"/v1/comments/{first}").status_code == 204
    edit_path = f"/v1/comments/{second}"
    limited = client.patch(
        edit_path, json={"body": "Eleventh"}, headers={"Origin": "http://localhost:3000"},
    )
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 600
    assert limited.headers["cache-control"] == "private, no-store"
    assert limited.headers["access-control-expose-headers"] == "Retry-After"
    assert "Too many comment edits" in limited.json()["detail"]
    assert client.patch(edit_path, json={"body": "Edit 9"}).status_code == 200
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-editor"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "another-editor-attempt",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    other = client.post(path, json={"body": "Other user's comment"}).json()["id"]
    assert client.patch(f"/v1/comments/{other}", json={"body": "Other edit"}).status_code == 200
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    with Session(get_engine(settings.database_url)) as session:
        edits = session.scalars(select(QuizCommentEdit).where(
            QuizCommentEdit.comment_id.in_([first, second])
        ).order_by(QuizCommentEdit.id)).all()
        assert len(edits) == 10
        edits[0].created_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        session.commit()
    assert client.patch(edit_path, json={"body": "After expiry"}).status_code == 200
    assert client.patch(edit_path, json={"body": "Too soon"}).status_code == 429


@pytest.mark.parametrize("same_body", [False, True])
def test_concurrent_comment_edits_respect_limit_and_preserve_history(
    quiz_client, monkeypatch, same_body
):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_EDIT_LIMIT", 1)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "concurrent-comment-edit",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    created = client.post(f"/v1/quizzes/{quiz_id}/comments", json={"body": "Original"})
    comment_id = created.json()["id"]
    barrier = Barrier(2)

    def edit(index):
        barrier.wait()
        body = "Same edit" if same_body else f"Edit {index}"
        return client.patch(f"/v1/comments/{comment_id}", json={"body": body})

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(edit, range(2)))
    assert sorted(response.status_code for response in responses) == (
        [200, 200] if same_body else [200, 429]
    )
    with Session(get_engine(settings.database_url)) as session:
        history = session.scalars(select(QuizCommentEdit)).all()
        assert len(history) == 1
        assert history[0].previous_body == "Original"


def test_comment_edit_waiting_for_moderation_cannot_edit_removed_comment(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    engine = get_engine(settings.database_url)
    if engine.dialect.name != "postgresql":
        pytest.skip("requires PostgreSQL row locks")
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "moderated-comment-edit",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    comment_id = client.post(
        f"/v1/quizzes/{quiz_id}/comments", json={"body": "Original"}
    ).json()["id"]
    waiting = Event()
    original_lock = comments.lock_active_user

    def signal_lock(session, user_id):
        original_lock(session, user_id)
        waiting.set()

    monkeypatch.setattr(comments, "lock_active_user", signal_lock)
    with Session(engine) as moderator:
        comment = moderator.get(QuizComment, comment_id)
        comment.status = "REMOVED"
        moderator.flush()
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(
                client.patch, f"/v1/comments/{comment_id}", json={"body": "After removal"},
            )
            try:
                assert waiting.wait(timeout=5)
            finally:
                moderator.commit()
            assert result.result(timeout=5).status_code == 404
    with Session(engine) as session:
        assert session.get(QuizComment, comment_id).body == "Original"
        assert session.query(QuizCommentEdit).count() == 0


def test_comment_edit_revision_conflicts_and_safe_retries(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_EDIT_LIMIT", 1)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-revision-test",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    created = client.post(f"/v1/quizzes/{quiz_id}/comments", json={"body": "Original"}).json()
    assert created["editRevision"] == 0
    path = f"/v1/comments/{created['id']}"
    payload = {"body": "New text", "expectedRevision": 0}
    edited = client.patch(path, json=payload)
    assert edited.status_code == 200
    assert edited.json()["editRevision"] == 1
    replay = client.patch(path, json=payload)
    assert replay.status_code == 200
    assert replay.json() == edited.json()
    conflict = client.patch(path, json={"body": "Stale edit", "expectedRevision": 0})
    assert conflict.status_code == 409
    assert conflict.headers["cache-control"] == "private, no-store"
    assert client.patch(path, json={"body": "New text", "expectedRevision": 2}).status_code == 409
    assert client.patch(path, json={"body": "New text", "expectedRevision": -1}).status_code == 422
    assert client.patch(path, json={"body": "Next", "expectedRevision": 1}).status_code == 429
    with Session(get_engine(settings.database_url)) as session:
        history = session.scalars(select(QuizCommentEdit)).all()
        assert len(history) == 1
        assert history[0].previous_body == "Original"
    listed = client.get(f"/v1/quizzes/{quiz_id}/comments").json()["items"][0]
    assert listed["body"] == "New text"
    assert listed["editRevision"] == 1
    monkeypatch.setattr(comments, "COMMENT_EDIT_LIMIT", 4)
    assert client.patch(path, json={"body": "Later", "expectedRevision": 1}).json()[
        "editRevision"
    ] == 2
    assert client.patch(path, json={"body": "New text", "expectedRevision": 2}).json()[
        "editRevision"
    ] == 3
    assert client.patch(path, json=payload).status_code == 409
    legacy = client.patch(path, json={"body": "Legacy edit"})
    assert legacy.status_code == 200
    assert legacy.json()["editRevision"] == 4


def test_concurrent_versioned_comment_edits_reject_stale_write(quiz_client):
    client, quiz_id, version_id = quiz_client
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "concurrent-comment-revision",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    created = client.post(f"/v1/quizzes/{quiz_id}/comments", json={"body": "Original"}).json()
    barrier = Barrier(2)

    def edit(index):
        barrier.wait()
        return client.patch(f"/v1/comments/{created['id']}", json={
            "body": f"Edit {index}", "expectedRevision": created["editRevision"],
        })

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(edit, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    successful = next(response for response in responses if response.status_code == 200)
    assert successful.json()["editRevision"] == 1
    with Session(get_engine(settings.database_url)) as session:
        comment = session.get(QuizComment, created["id"])
        assert comment.body == successful.json()["body"]
        assert comment.edit_revision == 1
        assert session.query(QuizCommentEdit).count() == 1


def test_comment_retries_are_safe_at_limit_and_after_edit_or_deletion(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_LIMIT", 2)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-retry-attempt",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    path = f"/v1/quizzes/{quiz_id}/comments"
    parent = client.post(path, json={"body": "Parent"}).json()
    payload = {
        "body": "  A reply  ", "parentId": parent["id"], "idempotencyKey": str(uuid.uuid4()),
    }
    original = client.post(path, json=payload)
    assert original.status_code == 201
    replay = client.post(path, json={**payload, "body": "A reply"})
    assert replay.status_code == 200
    assert replay.json() == original.json()
    assert replay.headers["cache-control"] == "private, no-store"
    conflict = client.post(path, json={**payload, "body": "Different"})
    assert conflict.status_code == 409
    assert conflict.headers["cache-control"] == "private, no-store"
    assert client.post(path, json={**payload, "parentId": None}).status_code == 409
    assert client.post(path, json={"body": "Another"}).status_code == 429
    comment_id = original.json()["id"]
    assert client.patch(f"/v1/comments/{comment_id}", json={"body": "Updated"}).status_code == 200
    assert client.post(path, json=payload).json()["body"] == "Updated"
    assert client.delete(f"/v1/comments/{comment_id}").status_code == 204
    assert client.post(path, json=payload).status_code == 409
    with Session(get_engine(settings.database_url)) as session:
        assert session.get(QuizComment, comment_id).request_hash is None
        assert session.query(QuizComment).count() == 2


def test_comment_key_is_bound_to_quiz_and_author(quiz_client):
    client, quiz_id, version_id = quiz_client
    other_quiz_id = uuid.uuid4()
    with Session(get_engine(settings.database_url)) as session:
        session.add(Quiz(
            id=other_quiz_id, lifecycle="PUBLISHED", visibility="PUBLIC",
            question_version_id=version_id,
        ))
        session.commit()
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-key-quiz",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    payload = {"body": "Shared key", "idempotencyKey": str(uuid.uuid4())}
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json=payload).status_code == 201
    assert client.post(f"/v1/quizzes/{other_quiz_id}/comments", json=payload).status_code == 409
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-author"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "other-comment-key",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    assert client.post(f"/v1/quizzes/{quiz_id}/comments", json=payload).status_code == 201


def test_concurrent_comment_retries_create_one_comment(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_LIMIT", 1)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "comment-concurrent-retry",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    payload = {"body": "Only once", "idempotencyKey": str(uuid.uuid4())}
    barrier = Barrier(2)

    def submit():
        barrier.wait()
        return client.post(f"/v1/quizzes/{quiz_id}/comments", json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: submit(), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json() == responses[1].json()
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(QuizComment).count() == 1


def test_comment_retry_does_not_bypass_parent_author_block(quiz_client):
    client, quiz_id, version_id = quiz_client
    for uid in ("test-user", "reply-author"):
        app.dependency_overrides[require_firebase_user] = lambda uid=uid: {"uid": uid}
        if uid == "reply-author":
            assert client.post("/v1/me/bootstrap").status_code == 200
        assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
            "questionVersionId": str(version_id), "optionId": "a",
            "idempotencyKey": f"block-retry-{uid}",
        }).status_code == 200
        assert client.post("/v1/me/community-guidelines/accept").status_code == 204
        if uid == "test-user":
            parent = client.post(f"/v1/quizzes/{quiz_id}/comments", json={"body": "Parent"}).json()
    payload = {"body": "Reply", "parentId": parent["id"], "idempotencyKey": str(uuid.uuid4())}
    path = f"/v1/quizzes/{quiz_id}/comments"
    assert client.post(path, json=payload).status_code == 201
    assert client.put(f"/v1/users/{parent['authorId']}/block").status_code == 204
    assert client.post(path, json=payload).status_code == 403


def test_report_limit_preserves_retries_and_is_per_user(quiz_client, monkeypatch):
    client, quiz_id, _ = quiz_client
    monkeypatch.setattr(comments, "REPORT_LIMIT", 1)
    with Session(get_engine(settings.database_url)) as session:
        target = User(firebase_uid="target-user", handle_normalized="target-user", state="ACTIVE")
        session.add(target)
        session.commit()
        target_id = target.id
    quiz_report = {"targetType": "QUIZ", "targetId": str(quiz_id), "reason": "SPAM"}
    user_report = {"targetType": "USER", "targetId": str(target_id), "reason": "ABUSE"}
    first = client.post("/v1/reports", json=quiz_report)
    assert first.status_code == 201
    limited = client.post("/v1/reports", json=user_report)
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["retry-after"]) <= 3600
    assert client.post("/v1/reports", json=quiz_report).json()["id"] == first.json()["id"]
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-reporter"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.post("/v1/reports", json=user_report).status_code == 201
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    with Session(get_engine(settings.database_url)) as session:
        report = session.get(ContentReport, uuid.UUID(first.json()["id"]))
        report.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
        session.commit()
    assert client.post("/v1/reports", json=user_report).status_code == 201


def test_default_creation_limits_allow_ten_then_reject(quiz_client):
    client, quiz_id, version_id = quiz_client
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "default-creation-limits",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    with Session(get_engine(settings.database_url)) as session:
        targets = [
            User(firebase_uid=f"target-{i}", handle_normalized=f"target-{i}", state="ACTIVE")
            for i in range(11)
        ]
        session.add_all(targets)
        session.commit()
        target_ids = [str(target.id) for target in targets]
    comment_path = f"/v1/quizzes/{quiz_id}/comments"
    for i, target_id in enumerate(target_ids):
        comment = client.post(comment_path, json={"body": f"Comment {i}"})
        report = client.post("/v1/reports", json={
            "targetType": "USER", "targetId": target_id, "reason": "SPAM",
        })
        expected = 201 if i < 10 else 429
        assert comment.status_code == expected
        assert report.status_code == expected


def test_concurrent_comment_creations_respect_limit(quiz_client, monkeypatch):
    client, quiz_id, version_id = quiz_client
    monkeypatch.setattr(comments, "COMMENT_LIMIT", 1)
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json={
        "questionVersionId": str(version_id), "optionId": "a",
        "idempotencyKey": "concurrent-comment-limit",
    }).status_code == 200
    assert client.post("/v1/me/community-guidelines/accept").status_code == 204
    barrier = Barrier(2)

    def submit(index):
        barrier.wait()
        return client.post(f"/v1/quizzes/{quiz_id}/comments", json={"body": f"Comment {index}"})

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(submit, range(2)))
    assert sorted(response.status_code for response in responses) == [201, 429]
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(QuizComment).count() == 1


def test_concurrent_report_creations_respect_limit(quiz_client, monkeypatch):
    client, quiz_id, _ = quiz_client
    monkeypatch.setattr(comments, "REPORT_LIMIT", 1)
    with Session(get_engine(settings.database_url)) as session:
        target = User(firebase_uid="target-user", handle_normalized="target-user", state="ACTIVE")
        session.add(target)
        session.commit()
        target_id = target.id
    payloads = [
        {"targetType": "QUIZ", "targetId": str(quiz_id), "reason": "SPAM"},
        {"targetType": "USER", "targetId": str(target_id), "reason": "ABUSE"},
    ]
    barrier = Barrier(2)

    def submit(payload):
        barrier.wait()
        return client.post("/v1/reports", json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(submit, payloads))
    assert sorted(response.status_code for response in responses) == [201, 429]
    successful_index = next(
        i for i, response in enumerate(responses) if response.status_code == 201
    )
    assert client.post("/v1/reports", json=payloads[successful_index]).json() == (
        responses[successful_index].json()
    )
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(ContentReport).count() == 1


def test_attempt_persists_and_retries_are_safe(quiz_client):
    client, quiz_id, version_id = quiz_client
    payload = {"questionVersionId": str(version_id), "optionId": "a",
               "idempotencyKey": "request-123"}
    assert client.get(f"/v1/quizzes/{quiz_id}/attempt").status_code == 404
    first = client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload)
    assert first.status_code == 200
    assert first.json()["correct"] is True
    assert first.json()["explanation"] == "Example explanation."
    retry = client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload)
    assert retry.status_code == 200
    assert retry.json()["attemptId"] == first.json()["attemptId"]
    saved = client.get(f"/v1/quizzes/{quiz_id}/attempt")
    assert saved.json()["attemptId"] == first.json()["attemptId"]
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt",
                       json={**payload, "optionId": "b"}).status_code == 409
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt",
                       json={**payload, "idempotencyKey": "different-key"}).status_code == 409


def test_invalid_or_unrelated_question_is_not_graded(quiz_client):
    client, quiz_id, version_id = quiz_client
    payload = {"questionVersionId": str(version_id), "optionId": "unknown",
               "idempotencyKey": "request-123"}
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload).status_code == 400
    payload["optionId"] = "a"
    payload["questionVersionId"] = str(uuid.uuid4())
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload).status_code == 409


def test_concurrent_retries_record_one_attempt(quiz_client):
    client, quiz_id, version_id = quiz_client
    payload = {"questionVersionId": str(version_id), "optionId": "a",
               "idempotencyKey": "concurrent-123"}
    barrier = Barrier(2)

    def submit():
        barrier.wait()
        return client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: submit(), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json()["attemptId"] == responses[1].json()["attemptId"]


def test_draft_question_is_not_public(quiz_client):
    client, quiz_id, version_id = quiz_client
    with Session(get_engine(settings.database_url)) as session:
        question = session.get(QuestionVersion, version_id)
        question.status = "DRAFT"
        session.commit()
    assert client.get(f"/v1/quizzes/{quiz_id}").status_code == 404
    assert client.get(f"/v1/quizzes/{quiz_id}/attempt").status_code == 404


def test_bootstrap_does_not_invent_terms_acceptance(quiz_client):
    client, _, _ = quiz_client
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "new-user"}
    response = client.post("/v1/me/bootstrap")
    assert response.status_code == 200
    assert response.json()["termsAccepted"] is False


def test_seed_creates_a_linked_demo_idempotently(quiz_client):
    seed()
    seed()
    with Session(get_engine(settings.database_url)) as session:
        quiz = session.get(Quiz, QUIZ_ID)
        assert quiz.question_version_id == VERSION_ID
        assert quiz.lifecycle == "DEMO"
        for _, version_id, quiz_id, *_ in DEMO_QUESTIONS:
            assert session.get(Quiz, quiz_id).question_version_id == version_id


def test_topic_following_feed_is_private_and_idempotent(quiz_client):
    client, quiz_id, version_id = quiz_client
    with Session(get_engine(settings.database_url)) as session:
        first = Topic(slug="first", name="First", active=True)
        second = Topic(slug="second", name="Second", active=True)
        session.add_all([first, second])
        session.flush()
        first_id, second_id = first.id, second.id
        session.add_all([
            QuestionTopic(question_version_id=version_id, topic_id=first_id),
            QuestionTopic(question_version_id=version_id, topic_id=second_id),
        ])
        session.commit()

    assert client.get("/v1/feed?scope=following").status_code == 401
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    assert client.get("/v1/feed?scope=following").json()["items"] == []
    for topic_id in (first_id, second_id):
        assert client.put(f"/v1/topics/{topic_id}/follow").status_code == 204
        assert client.put(f"/v1/topics/{topic_id}/follow").status_code == 204
    response = client.get("/v1/feed?scope=following")
    assert response.headers["cache-control"] == "private, no-store"
    assert [item["quiz"]["id"] for item in response.json()["items"]] == [str(quiz_id)]
    assert "explanation" not in response.text
    assert set(client.get("/v1/me/topics").json()) == {str(first_id), str(second_id)}

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/topics").json() == []
    assert client.get("/v1/feed?scope=following").json()["items"] == []
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    for topic_id in (first_id, second_id):
        assert client.delete(f"/v1/topics/{topic_id}/follow").status_code == 204
        assert client.delete(f"/v1/topics/{topic_id}/follow").status_code == 204
    assert client.get("/v1/feed?scope=following").json()["items"] == []


def test_following_pagination_and_inactive_topics(quiz_client):
    client, _, _ = quiz_client
    seed()
    seed_social_topics()
    seed_social_topics()
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    topics = client.get("/v1/topics").json()
    for topic in topics:
        assert client.put(f"/v1/topics/{topic['id']}/follow").status_code == 204
    ids, cursor = [], None
    while True:
        params = {"scope": "following", "limit": 1}
        if cursor:
            params["cursor"] = cursor
        result = client.get("/v1/feed", params=params)
        assert result.status_code == 200
        ids.extend(item["quiz"]["id"] for item in result.json()["items"])
        cursor = result.json()["nextCursor"]
        if cursor is None:
            break
        assert client.get("/v1/feed", params={"cursor": cursor}).status_code == 400
    assert len(set(ids)) == len(DEMO_QUESTIONS)
    with Session(get_engine(settings.database_url)) as session:
        topic = session.scalar(select(Topic).where(Topic.slug == "probability"))
        topic.active = False
        session.commit()
        inactive_id = topic.id
    assert client.put(f"/v1/topics/{inactive_id}/follow").status_code == 404
    assert str(inactive_id) not in client.get("/v1/me/topics").json()
    assert len(client.get("/v1/feed?scope=following").json()["items"]) == len(DEMO_QUESTIONS) - 1


def test_creator_profiles_and_following_feed(quiz_client):
    client, quiz_id, _ = quiz_client
    with Session(get_engine(settings.database_url)) as session:
        creator = User(
            firebase_uid="creator-user",
            handle_normalized="creator-user",
            state="ACTIVE",
        )
        session.add(creator)
        session.flush()
        creator_id = creator.id
        quiz = session.get(Quiz, quiz_id)
        quiz.author_id = creator_id
        follower_id = session.scalar(select(User.id).where(User.firebase_uid == "test-user"))
        topic = Topic(slug="creator-posts", name="Creator posts", active=True)
        session.add(topic)
        session.flush()
        topic_id = topic.id
        session.add(QuestionTopic(question_version_id=quiz.question_version_id, topic_id=topic_id))
        session.commit()

    profile = client.get(f"/v1/users/{creator_id}")
    assert profile.status_code == 200
    assert profile.json() == {
        "id": str(creator_id),
        "displayName": f"Learner-{creator_id.hex[:6]}",
        "quizCount": 1,
        "followerCount": 0,
    }
    assert "creator-user" not in profile.text
    assert client.get("/v1/me/creators").status_code == 200
    assert client.get("/v1/me/creators").json() == []
    assert client.put(f"/v1/users/{follower_id}/follow").status_code == 400

    followed_response = client.put(f"/v1/users/{creator_id}/follow")
    assert followed_response.status_code == 200
    assert followed_response.headers["cache-control"] == "private, no-store"
    assert followed_response.json() == {"following": True, "followerCount": 1}
    assert client.put(f"/v1/users/{creator_id}/follow").json() == {
        "following": True,
        "followerCount": 1,
    }
    assert client.put(f"/v1/topics/{topic_id}/follow").status_code == 204
    assert client.put(f"/v1/topics/{topic_id}/follow").status_code == 204
    followed = client.get("/v1/me/creators")
    assert followed.headers["cache-control"] == "private, no-store"
    assert followed.json() == [str(creator_id)]
    assert client.get(f"/v1/users/{creator_id}").json()["followerCount"] == 1

    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    feed = client.get("/v1/feed?scope=following")
    assert feed.status_code == 200
    assert [item["quiz"]["id"] for item in feed.json()["items"]] == [str(quiz_id)]
    assert len(feed.json()["items"]) == 1
    assert feed.json()["items"][0]["quiz"]["authorId"] == str(creator_id)
    assert feed.json()["items"][0]["quiz"]["authorLabel"] == f"Learner-{creator_id.hex[:6]}"

    unfollowed_response = client.delete(f"/v1/users/{creator_id}/follow")
    assert unfollowed_response.status_code == 200
    assert unfollowed_response.headers["cache-control"] == "private, no-store"
    assert unfollowed_response.json() == {"following": False, "followerCount": 0}
    assert client.delete(f"/v1/users/{creator_id}/follow").json() == {
        "following": False,
        "followerCount": 0,
    }
    following_after_unfollow = client.get("/v1/feed?scope=following").json()["items"]
    assert [item["quiz"]["id"] for item in following_after_unfollow] == [str(quiz_id)]
    assert client.delete(f"/v1/topics/{topic_id}/follow").status_code == 204
    assert client.delete(f"/v1/topics/{topic_id}/follow").status_code == 204
    assert client.get("/v1/me/creators").json() == []
    assert client.get("/v1/feed?scope=following").json()["items"] == []

    assert client.put(f"/v1/users/{creator_id}/block").status_code == 204
    assert client.put(f"/v1/users/{creator_id}/follow").status_code == 403
    with Session(get_engine(settings.database_url)) as session:
        assert session.query(UserFollow).count() == 0


CREATOR_DRAFT = {
    "stem": "Which value is two plus two?",
    "options": [{"id": "a", "text": "3"}, {"id": "b", "text": "4"}],
    "correctOptionId": "b",
    "explanation": "Adding two and two gives four.",
    "language": "en",
    "difficulty": "BEGINNER",
    "sourceTitle": "Original work",
    "sourceUrl": "https://example.org/source",
    "rightsStatement": "This is original work created by me.",
}


def test_creator_draft_is_private_until_moderator_approval(quiz_client, monkeypatch):
    client, _, _ = quiz_client
    invalid = {**CREATOR_DRAFT, "options": [
        {"id": "a", "text": "3"}, {"id": "a", "text": "4"},
    ]}
    assert client.post("/v1/me/creator-drafts", json=invalid).status_code == 422
    invalid_url = {**CREATOR_DRAFT, "sourceUrl": "http://example.org/source"}
    assert client.post("/v1/me/creator-drafts", json=invalid_url).status_code == 422

    created = client.post("/v1/me/creator-drafts", json=CREATOR_DRAFT)
    assert created.status_code == 201
    assert created.headers["cache-control"] == "private, no-store"
    draft = created.json()
    quiz_id = draft["quizId"]
    version_id = draft["versionId"]
    assert draft["status"] == "DRAFT"
    assert draft["correctOptionId"] == "b"
    assert client.get("/v1/me/creator-drafts").json()[0]["quizId"] == quiz_id
    public_ids = {item["quiz"]["id"] for item in client.get("/v1/feed").json()["items"]}
    assert quiz_id not in public_ids
    assert client.get(f"/v1/quizzes/{quiz_id}").status_code == 404

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/creator-drafts").json() == []
    assert client.put(f"/v1/me/creator-drafts/{quiz_id}", json=CREATOR_DRAFT).status_code == 404
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}

    assert client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit",
        json={"rightsAttested": False},
    ).status_code == 422
    submitted = client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit",
        json={"rightsAttested": True},
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "SUBMITTED"
    assert client.put(
        f"/v1/me/creator-drafts/{quiz_id}", json=CREATOR_DRAFT
    ).status_code == 409
    assert client.get(f"/v1/quizzes/{quiz_id}").status_code == 404

    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    assert client.post(
        f"/v1/admin/creator-submissions/{version_id}/approve",
        json={"reviewNote": None},
    ).status_code == 403
    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    assert client.get("/v1/admin/creator-submissions").status_code == 403
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    queue = client.get("/v1/admin/creator-submissions")
    assert queue.status_code == 200
    assert queue.headers["cache-control"] == "private, no-store"
    assert queue.json()[0]["versionId"] == version_id
    assert queue.json()[0]["correctOptionId"] == "b"
    assert queue.json()[0]["creatorLabel"].startswith("Learner-")
    approved = client.post(
        f"/v1/admin/creator-submissions/{version_id}/approve",
        json={"reviewNote": "Answer and source reviewed."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "PUBLISHED"
    assert client.get("/v1/admin/creator-submissions").json() == []

    public_quiz = client.get(f"/v1/quizzes/{quiz_id}")
    assert public_quiz.status_code == 200
    assert public_quiz.json()["stem"] == CREATOR_DRAFT["stem"]
    assert public_quiz.json()["authorLabel"].startswith("Learner-")
    assert "correctOptionId" not in public_quiz.json()
    assert "explanation" not in public_quiz.json()
    assert "rightsStatement" not in public_quiz.json()
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    assert client.put(
        f"/v1/me/creator-drafts/{quiz_id}",
        json={**CREATOR_DRAFT, "stem": "Changed after approval?"},
    ).status_code == 409
    with Session(get_engine(settings.database_url)) as session:
        version = session.get(QuestionVersion, uuid.UUID(version_id))
        assert version.status == "APPROVED"
        assert version.rights_attested_at is not None
        assert version.reviewed_at is not None
        assert version.review_notes == "Answer and source reviewed."
        assert version.reviewed_by is not None
        assert session.query(QuestionReference).filter_by(
            question_version_id=uuid.UUID(version_id)
        ).one().source_url == CREATOR_DRAFT["sourceUrl"]


def test_rejected_creator_submission_keeps_review_history_for_revision(quiz_client, monkeypatch):
    client, _, _ = quiz_client
    created = client.post("/v1/me/creator-drafts", json=CREATOR_DRAFT)
    quiz_id = created.json()["quizId"]
    first_version_id = created.json()["versionId"]
    assert client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit",
        json={"rightsAttested": True},
    ).status_code == 200

    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.post(
        f"/v1/admin/creator-submissions/{first_version_id}/reject",
        json={"reviewNote": "No."},
    ).status_code == 422
    rejected = client.post(
        f"/v1/admin/creator-submissions/{first_version_id}/reject",
        json={"reviewNote": "Please verify the explanation."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert client.get(f"/v1/quizzes/{quiz_id}").status_code == 404

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    drafts = client.get("/v1/me/creator-drafts")
    assert drafts.json()[0]["reviewNotes"] == "Please verify the explanation."
    revision_payload = {
        **CREATOR_DRAFT,
        "stem": "Which number results from adding two and two?",
        "correctOptionId": "a",
    }
    revised = client.post(
        f"/v1/me/creator-drafts/{quiz_id}/revise", json=revision_payload
    )
    assert revised.status_code == 200
    assert revised.json()["status"] == "DRAFT"
    second_version_id = revised.json()["versionId"]
    assert second_version_id != first_version_id
    updated = client.put(
        f"/v1/me/creator-drafts/{quiz_id}",
        json={**revision_payload, "explanation": "The sum is four."},
    )
    assert updated.status_code == 200
    assert updated.json()["versionId"] == second_version_id
    assert updated.json()["correctOptionId"] == "a"
    assert client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit",
        json={"rightsAttested": True},
    ).status_code == 200
    assert client.put(
        f"/v1/me/creator-drafts/{quiz_id}", json=revision_payload
    ).status_code == 409

    with Session(get_engine(settings.database_url)) as session:
        first_version = session.get(QuestionVersion, uuid.UUID(first_version_id))
        second_version = session.get(QuestionVersion, uuid.UUID(second_version_id))
        quiz = session.get(Quiz, uuid.UUID(quiz_id))
        assert first_version.status == "REJECTED"
        assert first_version.review_notes == "Please verify the explanation."
        assert second_version.supersedes_id == uuid.UUID(first_version_id)
        assert second_version.status == "SUBMITTED"
        assert quiz.question_version_id == uuid.UUID(second_version_id)


def test_feed_filters_paginates_and_protects_results(quiz_client):
    client, quiz_id, version_id = quiz_client
    seed()
    guest = client.get("/v1/feed", params={"limit": 1})
    assert guest.status_code == 200
    assert guest.headers["cache-control"] == "private, no-store"
    assert "explanation" not in guest.text
    assert guest.json()["items"][0]["attempt"] is None
    assert client.get("/v1/feed?mode=completed").status_code == 401
    assert client.get("/v1/feed?cursor=invalid").status_code == 400

    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    payload = {"questionVersionId": str(version_id), "optionId": "a",
               "idempotencyKey": "feed-attempt-123"}
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload).status_code == 200
    completed = client.get("/v1/feed?mode=completed").json()["items"]
    assert [item["quiz"]["id"] for item in completed] == [str(quiz_id)]
    assert completed[0]["attempt"]["explanation"] == "Example explanation."
    unattempted = client.get("/v1/feed?mode=unattempted").json()["items"]
    assert len(unattempted) == len(DEMO_QUESTIONS)
    assert all(item["attempt"] is None for item in unattempted)
    assert "explanation" not in str(unattempted)

    found = []
    cursor = None
    while True:
        params = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        response = client.get("/v1/feed", params=params)
        assert response.status_code == 200
        result = response.json()
        found.extend(result["items"])
        cursor = result["nextCursor"]
        if not cursor:
            break
    assert len(found) == len(DEMO_QUESTIONS) + 1
    assert len({item["quiz"]["id"] for item in found}) == len(found)
    assert found[-1]["quiz"]["id"] == str(quiz_id)

    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "other-user"}
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/feed?mode=completed").json()["items"] == []
    assert "Example explanation." not in client.get("/v1/feed").text

    with Session(get_engine(settings.database_url)) as session:
        version = session.scalar(select(QuestionVersion).where(QuestionVersion.id == version_id))
        version.status = "DRAFT"
        session.commit()
    assert str(quiz_id) not in client.get("/v1/feed").text


def test_progress_is_private_and_counts_first_attempts(quiz_client):
    client, quiz_id, version_id = quiz_client
    response = client.get("/v1/me/progress")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["firstAttempts"] == 0
    assert response.json()["accuracyPercent"] is None

    payload = {"questionVersionId": str(version_id), "optionId": "b",
               "idempotencyKey": "progress-attempt-123"}
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload).status_code == 200
    assert client.post(f"/v1/quizzes/{quiz_id}/attempt", json=payload).status_code == 200
    result = client.get("/v1/me/progress").json()
    assert result["firstAttempts"] == 1
    assert result["correct"] == 0
    assert result["accuracyPercent"] == 0
    assert result["firstAttemptAt"] is not None
    assert result["lastAttemptAt"] is not None

    seed()
    assert client.post(f"/v1/quizzes/{QUIZ_ID}/attempt", json={
        "questionVersionId": str(VERSION_ID), "optionId": "a",
        "idempotencyKey": "progress-correct-123",
    }).status_code == 200
    result = client.get("/v1/me/progress").json()
    assert result["firstAttempts"] == 2
    assert result["correct"] == 1
    assert result["accuracyPercent"] == 50

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/progress").json()["firstAttempts"] == 0


def test_feed_and_progress_reject_invalid_authentication(quiz_client, monkeypatch):
    client, _, _ = quiz_client
    app.dependency_overrides.pop(require_firebase_user)
    monkeypatch.setattr(settings, "firebase_verification_only", True)
    get_firebase_app.cache_clear()
    assert client.get("/v1/me/progress").status_code == 401
    assert client.get("/v1/feed?mode=completed").status_code == 401
    assert client.get("/v1/feed", headers={"Authorization": "Bearer invalid"}).status_code == 401


@pytest.fixture
def exam_data(quiz_client):
    client, _, _ = quiz_client
    with Session(get_engine(settings.database_url)) as session:
        authority = ExamAuthority(
            id=uuid.uuid4(), name="Example Testing Authority", country="IN",
            official_url="https://example.org/", active=True,
        )
        track = ExamTrack(
            id=uuid.uuid4(), authority_id=authority.id, slug="example-track",
            title="Example Exam", aliases=["EXM"], languages=["en", "ta"],
            audience_scope="ADULT", status="PUBLISHED",
        )
        hidden_track = ExamTrack(
            id=uuid.uuid4(), authority_id=authority.id, slug="hidden-track",
            title="Hidden Exam", aliases=[], languages=["en"],
            audience_scope="ADULT", status="DRAFT",
        )
        child_track = ExamTrack(
            id=uuid.uuid4(), authority_id=authority.id, slug="school-track",
            title="School Exam", aliases=[], languages=["en"],
            audience_scope="MINORS", status="PUBLISHED",
        )
        session.add_all([authority, track, hidden_track, child_track])
        session.flush()
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        cycle_ids = [uuid.uuid4() for _ in range(4)]
        for index, cycle_id in enumerate(cycle_ids):
            session.add(ExamCycle(
                id=cycle_id, track_id=track.id, cycle_key=f"test-{index}",
                title=f"Example cycle {index}", status="ANNOUNCED",
                review_state="APPROVED" if index < 2 else "DRAFT",
                timezone="Asia/Kolkata", date_precision="UNKNOWN",
                source_url="https://example.org/notice" if index != 3 else None,
                verified_at=datetime.now(timezone.utc) if index != 3 else None,
                reviewed_by=reviewer.id if index < 2 else None,
                reviewed_at=datetime.now(timezone.utc) if index < 2 else None,
            ))
        session.commit()
    return client, cycle_ids


def test_exam_catalogue_hides_unreviewed_content_and_unknown_dates(exam_data):
    client, cycle_ids = exam_data
    response = client.get("/v1/exams", params={"q": "EXM", "country": "in"})
    assert response.status_code == 200
    track = response.json()["items"][0]
    assert track["slug"] == "example-track"
    assert {cycle["id"] for cycle in track["cycles"]} == {str(cycle_ids[0]), str(cycle_ids[1])}
    assert track["cycles"][0]["examStart"] is None
    assert track["cycles"][0]["datePrecision"] == "UNKNOWN"
    assert track["cycles"][0]["dateCertainty"] == "UNKNOWN"
    assert client.get("/v1/exams/hidden-track").status_code == 404
    assert client.get("/v1/exams/school-track").status_code == 404
    assert client.get(f"/v1/exam-cycles/{cycle_ids[2]}").status_code == 404
    assert client.get(f"/v1/exam-cycles/{cycle_ids[3]}").status_code == 404
    assert client.get("/v1/exams", params={"q": "%"}).json()["items"] == []


def test_exam_catalogue_filters_status_and_followed_cycles_before_pagination(exam_data):
    client, cycle_ids = exam_data
    with Session(get_engine(settings.database_url)) as session:
        first = session.get(ExamCycle, cycle_ids[0])
        first.status = "POSTPONED"
        authority = session.scalar(select(ExamAuthority))
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        for index in range(2):
            track = ExamTrack(
                id=uuid.uuid4(), authority_id=authority.id, slug=f"filtered-{index}",
                title=f"Filtered exam {index}", aliases=[], languages=["en"],
                audience_scope="ADULT", status="PUBLISHED",
            )
            session.add(track)
            session.flush()
            cycle = ExamCycle(
                id=uuid.uuid4(), track_id=track.id, cycle_key="cycle",
                title=f"Filtered cycle {index}", status="POSTPONED",
                review_state="APPROVED", timezone="UTC", date_precision="UNKNOWN",
                source_url="https://example.org/notice", verified_at=datetime.now(timezone.utc),
                reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc),
            )
            session.add(cycle)
            session.flush()
            cycle_ids.append(cycle.id)
        session.commit()

    response = client.get("/v1/exams", params={"status": "POSTPONED", "limit": 1})
    assert response.status_code == 200
    first_page = response.json()
    assert first_page["items"][0]["slug"] == "example-track"
    assert [cycle["id"] for cycle in first_page["items"][0]["cycles"]] == [str(cycle_ids[0])]
    second_page = client.get("/v1/exams", params={
        "status": "POSTPONED", "limit": 1, "cursor": first_page["nextCursor"],
    }).json()
    assert second_page["items"][0]["slug"] == "filtered-0"
    assert client.get("/v1/exams", params={"status": "DRAFT"}).status_code == 422
    assert client.get("/v1/exams", params={
        "status": "POSTPONED", "country": "US"
    }).json()["items"] == []

    for cycle_id in (cycle_ids[0], cycle_ids[1], cycle_ids[5]):
        assert client.put(f"/v1/me/exam-goals/{cycle_id}", json={}).status_code == 200
    with Session(get_engine(settings.database_url)) as session:
        user = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        session.add(UserExamGoal(user_id=user.id, cycle_id=cycle_ids[2], active=True))
        session.commit()
    all_followed = client.get("/v1/me/exams").json()["items"]
    assert {cycle["id"] for track in all_followed for cycle in track["cycles"]} == {
        str(cycle_ids[0]), str(cycle_ids[1]), str(cycle_ids[5])
    }
    followed = client.get("/v1/me/exams", params={"status": "POSTPONED", "limit": 1})
    assert followed.status_code == 200
    assert followed.headers["cache-control"] == "private, no-store"
    page = followed.json()
    assert [cycle["id"] for cycle in page["items"][0]["cycles"]] == [str(cycle_ids[0])]
    assert page["nextCursor"] is not None
    last = client.get("/v1/me/exams", params={
        "status": "POSTPONED", "limit": 1, "cursor": page["nextCursor"],
    }).json()
    assert last["items"][0]["slug"] == "filtered-1"
    assert last["nextCursor"] is None
    assert client.get("/v1/me/exams", params={"q": "filtered", "country": "in"}).json()[
        "items"
    ][0]["slug"] == "filtered-1"
    assert client.delete(f"/v1/me/exam-goals/{cycle_ids[0]}").status_code == 204
    assert client.get("/v1/me/exams", params={"status": "POSTPONED"}).json()["items"][0][
        "slug"
    ] == "filtered-1"
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-exam-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/exams").json()["items"] == []
    del app.dependency_overrides[require_firebase_user]
    assert client.get("/v1/me/exams").status_code == 401


def test_exam_goals_are_private_and_follow_unfollow_is_idempotent(exam_data):
    client, cycle_ids = exam_data
    for cycle_id in cycle_ids[:2]:
        for _ in range(2):
            response = client.put(f"/v1/me/exam-goals/{cycle_id}", json={})
            assert response.status_code == 200
            assert response.headers["cache-control"] == "private, no-store"
    assert client.put(f"/v1/me/exam-goals/{cycle_ids[0]}",
                      json={"preferredLanguage": "fr"}).status_code == 422
    assert client.put(f"/v1/me/exam-goals/{cycle_ids[2]}", json={}).status_code == 404
    assert len(client.get("/v1/me/exam-goals").json()) == 2
    assert client.delete(f"/v1/me/exam-goals/{cycle_ids[0]}").status_code == 204
    assert client.delete(f"/v1/me/exam-goals/{cycle_ids[0]}").status_code == 204
    assert [goal["cycleId"] for goal in client.get("/v1/me/exam-goals").json()] == [
        str(cycle_ids[1])
    ]
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-exam-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/me/exam-goals").json() == []
    assert client.delete(f"/v1/me/exam-goals/{cycle_ids[1]}").status_code == 204
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    assert len(client.get("/v1/me/exam-goals").json()) == 1


def test_concurrent_follow_creates_one_goal(exam_data):
    client, cycle_ids = exam_data
    barrier = Barrier(2)

    def follow():
        barrier.wait()
        return client.put(f"/v1/me/exam-goals/{cycle_ids[0]}", json={})

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: follow(), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    with Session(get_engine(settings.database_url)) as session:
        goals = session.scalars(
            select(UserExamGoal).where(UserExamGoal.cycle_id == cycle_ids[0])
        ).all()
        assert len(goals) == 1


def test_exam_dates_require_a_source_and_valid_range(exam_data):
    _, cycle_ids = exam_data
    with Session(get_engine(settings.database_url)) as session:
        cycle = session.get(ExamCycle, cycle_ids[3])
        cycle.exam_start = datetime(2026, 1, 1).date()
        cycle.date_precision = "DAY"
        with pytest.raises(IntegrityError):
            session.commit()


def test_exam_approval_requires_a_reviewer(exam_data):
    _, cycle_ids = exam_data
    with Session(get_engine(settings.database_url)) as session:
        cycle = session.get(ExamCycle, cycle_ids[2])
        cycle.review_state = "APPROVED"
        with pytest.raises(IntegrityError):
            session.commit()


def test_exam_date_certainty_is_public_and_requires_a_date(exam_data):
    client, cycle_ids = exam_data
    with Session(get_engine(settings.database_url)) as session:
        cycle = session.get(ExamCycle, cycle_ids[0])
        cycle.date_certainty = "TENTATIVE"
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        cycle = session.get(ExamCycle, cycle_ids[0])
        cycle.exam_start = datetime(2027, 12, 11).date()
        cycle.date_precision = "DAY"
        cycle.date_certainty = "TENTATIVE"
        cycle.status = "PLANNED"
        session.commit()
    result = client.get(f"/v1/exam-cycles/{cycle_ids[0]}")
    assert result.status_code == 200
    assert result.json()["examStart"] == "2027-12-11"
    assert result.json()["dateCertainty"] == "TENTATIVE"
    with Session(get_engine(settings.database_url)) as session:
        cycle = session.get(ExamCycle, cycle_ids[0])
        cycle.date_certainty = "INVALID"
        with pytest.raises(IntegrityError):
            session.commit()


def test_moderators_record_exam_cycle_notice_and_lifecycle_history(exam_data, monkeypatch):
    client, cycle_ids = exam_data
    cycle_id = cycle_ids[0]
    assert client.get("/v1/admin/exam-cycles").status_code == 403
    assert client.get(f"/v1/admin/exam-cycles/{cycle_id}/history").status_code == 403
    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    admin_cycles = client.get("/v1/admin/exam-cycles")
    assert admin_cycles.status_code == 200
    assert cycle_id in {uuid.UUID(item["id"]) for item in admin_cycles.json()}
    assert len(admin_cycles.json()) == 2

    retrieved_at = datetime.now(timezone.utc)
    exam_start = (retrieved_at.date() + timedelta(days=30)).isoformat()
    payload = {
        "status": "ANNOUNCED",
        "datePrecision": "DAY",
        "dateCertainty": "CONFIRMED",
        "examStart": exam_start,
        "examEnd": None,
        "sourceUrl": "https://example.org/updated-notice",
        "sourcePublishedOn": retrieved_at.date().isoformat(),
        "sourceRetrievedAt": retrieved_at.isoformat(),
        "sourceSha256": "a" * 64,
        "correctionReason": "Official notice confirmed the exam date.",
    }
    update = client.put(f"/v1/admin/exam-cycles/{cycle_id}/notice", json=payload)
    assert update.status_code == 200
    assert update.json()["dateCertainty"] == "CONFIRMED"
    assert update.json()["sourceSha256"] == "a" * 64

    postponed = {
        **payload,
        "status": "POSTPONED",
        "datePrecision": "UNKNOWN",
        "dateCertainty": "UNKNOWN",
        "examStart": None,
        "sourceUrl": "https://example.org/postponement-notice",
        "sourceSha256": "b" * 64,
        "correctionReason": "Authority postponed the examination.",
    }
    update = client.put(f"/v1/admin/exam-cycles/{cycle_id}/notice", json=postponed)
    assert update.status_code == 200
    assert update.json()["status"] == "POSTPONED"
    assert update.json()["examStart"] is None

    current = client.get(f"/v1/exam-cycles/{cycle_id}")
    assert current.status_code == 200
    assert current.json()["status"] == "POSTPONED"
    assert datetime.fromisoformat(
        current.json()["sourceRetrievedAt"].replace("Z", "+00:00")
    ) == retrieved_at
    history = client.get(f"/v1/exam-cycles/{cycle_id}/history")
    assert history.status_code == 200
    assert len(history.json()) == 2
    assert history.json()[0]["examStart"] == exam_start
    assert history.json()[0]["sourcePublishedOn"] == retrieved_at.date().isoformat()
    assert history.json()[0]["sourceSha256"] == "a" * 64
    assert history.json()[1]["correctionReason"] == postponed["correctionReason"]
    assert "reviewedBy" not in history.json()[0]
    admin_history = client.get(f"/v1/admin/exam-cycles/{cycle_id}/history")
    assert admin_history.status_code == 200
    assert all("reviewedBy" in entry for entry in admin_history.json())

    invalid = {**postponed, "correctionReason": "no", "status": "ANNOUNCED"}
    assert client.put(
        f"/v1/admin/exam-cycles/{cycle_id}/notice", json=invalid
    ).status_code == 422
    assert client.get(f"/v1/exam-cycles/{cycle_ids[2]}/history").status_code == 404
    with Session(get_engine(settings.database_url)) as session:
        entries = session.scalars(
            select(ExamCycleNoticeHistory).where(
                ExamCycleNoticeHistory.cycle_id == cycle_id
            )
        ).all()
        assert len(entries) == 2


def test_pilot_track_seed_is_idempotent_and_does_not_invent_cycles(quiz_client):
    client, _, _ = quiz_client
    seed_exam_tracks()
    seed_exam_tracks()
    items = client.get("/v1/exams").json()["items"]
    assert {item["slug"] for item in items} == {item[0] for item in PILOT_TRACKS}
    assert all(item["cycles"] == [] for item in items)


@pytest.fixture
def syllabus_data(exam_data, quiz_client):
    client, cycle_ids = exam_data
    _, first_quiz_id, first_version_id = quiz_client
    now = datetime.now(timezone.utc)
    with Session(get_engine(settings.database_url)) as session:
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        first_version = session.get(QuestionVersion, first_version_id)
        first_version.reviewed_by = reviewer.id
        first_version.approved_at = now
        versions = [
            SyllabusVersion(
                id=uuid.uuid4(), cycle_id=cycle_id, version_number=1, scope="Test subset",
                is_complete=False, is_current=True, review_state="APPROVED",
                source_url="https://example.org/syllabus", source_sha256="a" * 64,
                verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
            )
            for cycle_id in cycle_ids[:2]
        ]
        session.add_all(versions)
        session.flush()
        root = SyllabusNode(
            id=uuid.uuid4(), version_id=versions[0].id, code="paper",
            title="Paper", position=0,
        )
        session.add(root)
        session.flush()
        nodes = [
            SyllabusNode(
                id=uuid.uuid4(), version_id=versions[0].id, parent_id=root.id,
                code=code, title=title, position=index,
            )
            for index, (code, title) in enumerate(
                [("a", "Topic A"), ("b", "Topic B"), ("c", "Unmapped")]
            )
        ]
        other_node = SyllabusNode(
            id=uuid.uuid4(), version_id=versions[1].id, code="other",
            title="Other exam topic", position=0,
        )
        session.add_all([*nodes, other_node])
        second_question = Question(id=uuid.uuid4())
        second_version = QuestionVersion(
            id=uuid.uuid4(), question_id=second_question.id, version_number=1,
            question_type="SINGLE_CHOICE", language="en", stem="Second question?",
            options=[{"id": "a", "text": "Yes"}, {"id": "b", "text": "No"}],
            status="APPROVED", content_hash="second", approved_at=now, reviewed_by=reviewer.id,
        )
        session.add_all([second_question, second_version])
        session.flush()
        session.add_all([
            Quiz(id=uuid.uuid4(), lifecycle="PUBLISHED", visibility="PUBLIC",
                 question_version_id=first_version_id),
            Quiz(id=uuid.uuid4(), lifecycle="PUBLISHED", visibility="PUBLIC",
                 question_version_id=second_version.id),
            QuestionAnswerKey(
                question_version_id=second_version.id, answer_data={"option_ids": ["a"]}
            ),
        ])
        for question_id, node_id, state in [
            (first_version_id, nodes[0].id, "APPROVED"),
            (second_version.id, nodes[1].id, "APPROVED"),
            (first_version_id, other_node.id, "APPROVED"),
            (first_version_id, nodes[2].id, "DRAFT"),
        ]:
            session.add(QuestionExamMap(
                question_version_id=question_id, node_id=node_id, review_state=state,
                reviewed_by=reviewer.id if state == "APPROVED" else None,
                reviewed_at=now if state == "APPROVED" else None,
            ))
        session.commit()
        return client, cycle_ids, root.id, [node.id for node in nodes], first_quiz_id


def test_creator_categories_require_review_and_preserve_legacy_updates(syllabus_data, monkeypatch):
    client, cycles, root, nodes, _ = syllabus_data
    with Session(get_engine(settings.database_url)) as session:
        topic = Topic(slug="creator-category", name="Creator category", active=True)
        inactive = Topic(slug="inactive-category", name="Inactive", active=False)
        session.add_all([topic, inactive])
        session.flush()
        topic_id, inactive_id = str(topic.id), str(inactive.id)
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        now = datetime.now(timezone.utc)
        hidden_version = SyllabusVersion(
            id=uuid.uuid4(), cycle_id=cycles[2], version_number=1, scope="Hidden",
            is_complete=False, is_current=True, review_state="APPROVED",
            source_url="https://example.org/syllabus", source_sha256="b" * 64,
            verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
        )
        session.add(hidden_version)
        session.flush()
        hidden_node = SyllabusNode(
            id=uuid.uuid4(), version_id=hidden_version.id, code="hidden",
            title="Hidden", position=0,
        )
        session.add(hidden_node)
        hidden_id = str(hidden_node.id)
        session.commit()

    payload = {
        **CREATOR_DRAFT, "topicIds": [topic_id],
        "examNodeIds": [str(nodes[0]), str(nodes[1])],
    }
    for changes in (
        {"topicIds": [inactive_id]}, {"topicIds": [topic_id, topic_id]},
        {"topicIds": [str(uuid.uuid4()) for _ in range(11)]},
        {"examNodeIds": [str(root)]}, {"examNodeIds": [str(uuid.uuid4())]},
        {"examNodeIds": [hidden_id]},
        {"examNodeIds": [str(nodes[0]), str(nodes[0])]},
    ):
        assert client.post("/v1/me/creator-drafts", json={**payload, **changes}).status_code == 422
    created = client.post("/v1/me/creator-drafts", json=payload)
    assert created.status_code == 201
    draft = created.json()
    quiz_id, version_id = draft["quizId"], draft["versionId"]
    assert [topic["id"] for topic in draft["topics"]] == [topic_id]
    assert {mapping["nodeId"] for mapping in draft["examMappings"]} == {
        str(nodes[0]), str(nodes[1])
    }
    assert all(mapping["reviewState"] == "DRAFT" for mapping in draft["examMappings"])
    updated = client.put(f"/v1/me/creator-drafts/{quiz_id}", json=CREATOR_DRAFT)
    assert updated.status_code == 200
    assert updated.json()["topics"] == draft["topics"]
    assert updated.json()["examMappings"] == draft["examMappings"]
    assert client.get(f"/v1/feed?quizId={quiz_id}").json()["items"] == []
    assert client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit", json={"rightsAttested": True}
    ).status_code == 200

    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    assert client.post(
        f"/v1/admin/creator-submissions/{version_id}/approve", json={"approvedNodeIds": []}
    ).status_code == 403
    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    assert client.get("/v1/admin/creator-submissions").status_code == 403
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    queued = client.get("/v1/admin/creator-submissions").json()[0]
    assert queued["topics"][0]["id"] == topic_id
    assert len(queued["examMappings"]) == 2
    approve = f"/v1/admin/creator-submissions/{version_id}/approve"
    assert client.post(approve, json={}).status_code == 422
    assert client.post(approve, json={"approvedNodeIds": [str(nodes[2])]}).status_code == 422
    assert client.post(
        approve, json={"approvedNodeIds": [str(nodes[0]), str(nodes[0])]}
    ).status_code == 422
    result = client.post(approve, json={"approvedNodeIds": [str(nodes[0])]})
    assert result.status_code == 200
    with Session(get_engine(settings.database_url)) as session:
        mappings = session.scalars(select(QuestionExamMap).where(
            QuestionExamMap.question_version_id == uuid.UUID(version_id)
        )).all()
        states = {mapping.node_id: mapping for mapping in mappings}
        assert states[nodes[0]].review_state == "APPROVED"
        assert states[nodes[0]].reviewed_by is not None
        assert states[nodes[0]].reviewed_at is not None
        assert states[nodes[1]].review_state == "DRAFT"
        assert states[nodes[1]].reviewed_by is None
    public = client.get(f"/v1/feed?quizId={quiz_id}").json()["items"][0]
    assert [item["name"] for item in public["topics"]] == ["Creator category"]
    assert {item["cycleId"] for item in public["exams"]} == {str(cycles[0])}
    for node, expected in ((nodes[0], True), (nodes[1], False)):
        feed = client.get("/v1/feed", params={"examCycleId": str(cycles[0]), "nodeId": str(node)})
        assert (quiz_id in {item["quiz"]["id"] for item in feed.json()["items"]}) is expected


def test_creator_category_revision_preserves_history_and_allows_clear(syllabus_data, monkeypatch):
    client, cycles, _, nodes, _ = syllabus_data
    with Session(get_engine(settings.database_url)) as session:
        topic = Topic(slug="revision-category", name="Revision category", active=True)
        session.add(topic)
        session.flush()
        topic_id = str(topic.id)
        session.commit()
    created = client.post("/v1/me/creator-drafts", json={
        **CREATOR_DRAFT, "topicIds": [topic_id], "examNodeIds": [str(nodes[0])],
    }).json()
    quiz_id, old_version = created["quizId"], created["versionId"]
    assert client.post(
        f"/v1/me/creator-drafts/{quiz_id}/submit", json={"rightsAttested": True}
    ).status_code == 200
    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.post(
        f"/v1/admin/creator-submissions/{old_version}/reject",
        json={"reviewNote": "Please revise the explanation."},
    ).status_code == 200
    with Session(get_engine(settings.database_url)) as session:
        version = session.scalar(select(SyllabusVersion).where(
            SyllabusVersion.cycle_id == cycles[0], SyllabusVersion.is_current.is_(True)
        ))
        version.is_current = False
        session.commit()
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    revised = client.post(f"/v1/me/creator-drafts/{quiz_id}/revise", json=CREATOR_DRAFT)
    assert revised.status_code == 200
    assert revised.json()["topics"][0]["id"] == topic_id
    assert revised.json()["examMappings"][0]["nodeId"] == str(nodes[0])
    assert revised.json()["examMappings"][0]["selectable"] is False
    with Session(get_engine(settings.database_url)) as session:
        assert session.scalar(select(QuestionExamMap).where(
            QuestionExamMap.question_version_id == uuid.UUID(old_version)
        )).node_id == nodes[0]
    cleared = client.put(f"/v1/me/creator-drafts/{quiz_id}", json={
        **CREATOR_DRAFT, "topicIds": [], "examNodeIds": [],
    })
    assert cleared.status_code == 200
    assert cleared.json()["topics"] == []
    assert cleared.json()["examMappings"] == []


def test_creator_approval_rechecks_stale_exam_proposals(syllabus_data, monkeypatch):
    client, cycles, _, nodes, _ = syllabus_data
    created = client.post("/v1/me/creator-drafts", json={
        **CREATOR_DRAFT, "examNodeIds": [str(nodes[0])],
    }).json()
    assert client.post(
        f"/v1/me/creator-drafts/{created['quizId']}/submit", json={"rightsAttested": True}
    ).status_code == 200
    with Session(get_engine(settings.database_url)) as session:
        version = session.scalar(select(SyllabusVersion).where(
            SyllabusVersion.cycle_id == cycles[0], SyllabusVersion.is_current.is_(True)
        ))
        version.is_current = False
        session.commit()
    monkeypatch.setattr(settings, "moderator_firebase_uids", "moderator-user")
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "moderator-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    queue = client.get("/v1/admin/creator-submissions").json()
    assert queue[0]["examMappings"][0]["selectable"] is False
    approve = f"/v1/admin/creator-submissions/{created['versionId']}/approve"
    assert client.post(approve, json={"approvedNodeIds": [str(nodes[0])]}).status_code == 409
    assert client.get(f"/v1/quizzes/{created['quizId']}").status_code == 404
    assert client.post(approve, json={"approvedNodeIds": []}).status_code == 200
    assert client.get(f"/v1/feed?quizId={created['quizId']}").json()["items"][0]["exams"] == []


def test_syllabus_feed_filters_deduplicates_and_hides_drafts(syllabus_data):
    client, cycles, root_id, nodes, _ = syllabus_data
    result = client.get(f"/v1/exam-cycles/{cycles[0]}/syllabus")
    assert result.status_code == 200
    assert result.json()["isComplete"] is False
    assert [node["title"] for node in result.json()["nodes"][0]["children"]] == [
        "Topic A", "Topic B", "Unmapped",
    ]
    assert client.get(f"/v1/exam-cycles/{cycles[2]}/syllabus").status_code == 404
    assert client.get("/v1/feed", params={"nodeId": str(nodes[0])}).status_code == 422
    assert client.get("/v1/feed", params={
        "examCycleId": str(cycles[1]), "nodeId": str(nodes[0]),
    }).status_code == 404
    result = client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(root_id), "limit": 1,
    }).json()
    assert len(result["items"]) == 1
    assert result["syllabusVersionId"]
    cursor = result["nextCursor"]
    second = client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(root_id), "limit": 1, "cursor": cursor,
    }).json()
    assert len(second["items"]) == 1
    assert second["nextCursor"] is None
    assert result["items"][0]["quiz"]["questionId"] != second["items"][0]["quiz"]["questionId"]
    assert client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(nodes[0]), "cursor": cursor,
    }).status_code == 409
    assert client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(nodes[2]),
    }).json()["items"] == []


def test_topic_feed_and_discovery_labels_are_filtered_and_paginated(syllabus_data):
    client, cycles, _, nodes, _ = syllabus_data
    with Session(get_engine(settings.database_url)) as session:
        versions = [
            session.scalar(select(QuestionExamMap.question_version_id).where(
                QuestionExamMap.node_id == node,
                QuestionExamMap.review_state == "APPROVED",
            ))
            for node in nodes[:2]
        ]
        active = Topic(slug="discovery-topic", name="Discovery", active=True)
        inactive = Topic(slug="inactive-topic", name="Hidden", active=False)
        other = Topic(slug="other-topic", name="Other", active=True)
        session.add_all([active, inactive, other])
        session.flush()
        for version in versions:
            session.add(QuestionTopic(question_version_id=version, topic_id=active.id))
        session.add(QuestionTopic(question_version_id=versions[0], topic_id=inactive.id))
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        now = datetime.now(timezone.utc)
        hidden_syllabus = SyllabusVersion(
            id=uuid.uuid4(), cycle_id=cycles[2], version_number=1, scope="Hidden",
            is_complete=False, is_current=True, review_state="APPROVED",
            source_url="https://example.org/syllabus", source_sha256="b" * 64,
            verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
        )
        session.add(hidden_syllabus)
        session.flush()
        hidden_node = SyllabusNode(
            id=uuid.uuid4(), version_id=hidden_syllabus.id, code="hidden",
            title="Hidden", position=0,
        )
        session.add(hidden_node)
        session.flush()
        session.add_all([
            QuestionExamMap(
                question_version_id=versions[0], node_id=hidden_node.id,
                review_state="APPROVED", reviewed_by=reviewer.id, reviewed_at=now,
            ),
            QuestionExamMap(
                question_version_id=versions[0], node_id=nodes[1],
                review_state="APPROVED", reviewed_by=reviewer.id, reviewed_at=now,
            ),
        ])
        session.commit()

    all_items = client.get("/v1/feed", params={"topic": "discovery-topic"}).json()["items"]
    first_question = next(
        item for item in all_items if item["quiz"]["questionVersionId"] == str(versions[0])
    )
    labels = [exam["cycleId"] for exam in first_question["exams"]]
    assert set(labels) == {str(cycles[0]), str(cycles[1])}
    assert len(labels) == 2
    first = client.get("/v1/feed", params={"topic": "discovery-topic", "limit": 1})
    assert first.status_code == 200
    assert first.json()["items"][0]["topics"] == [{"slug": "discovery-topic", "name": "Discovery"}]
    assert {item["cycleId"] for item in first.json()["items"][0]["exams"]} <= {
        str(cycles[0]), str(cycles[1]),
    }
    assert first.json()["items"][0]["exams"]
    cursor = first.json()["nextCursor"]
    second = client.get("/v1/feed", params={
        "topic": "discovery-topic", "limit": 1, "cursor": cursor,
    })
    assert len(second.json()["items"]) == 1
    assert first.json()["items"][0]["quiz"]["questionId"] != (
        second.json()["items"][0]["quiz"]["questionId"]
    )
    assert client.get("/v1/feed", params={
        "topic": "other-topic", "cursor": cursor,
    }).status_code == 409
    assert client.get("/v1/feed", params={"topic": "inactive-topic"}).status_code == 404
    assert client.get("/v1/feed", params={"topic": "unknown"}).status_code == 404
    assert client.get("/v1/feed", params={"topic": "other-topic"}).json()["items"] == []
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    assert client.get("/v1/feed", params={
        "topic": "discovery-topic", "scope": "following", "cursor": "following",
    }).status_code == 400


def test_followed_exam_adds_reviewed_quizzes_to_following_feed(syllabus_data):
    client, cycles, _, nodes, _ = syllabus_data
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    assert client.get("/v1/feed", params={"scope": "following"}).json()["items"] == []
    assert client.put(f"/v1/me/exam-goals/{cycles[0]}", json={}).status_code == 200
    result = client.get("/v1/feed", params={"scope": "following"})
    assert len(result.json()["items"]) == 2
    assert len({item["quiz"]["questionId"] for item in result.json()["items"]}) == 2
    assert len(client.get("/v1/feed", params={
        "scope": "following", "examCycleId": str(cycles[0]), "nodeId": str(nodes[0]),
    }).json()["items"]) == 1
    assert client.delete(f"/v1/me/exam-goals/{cycles[0]}").status_code == 204
    assert client.get("/v1/feed", params={"scope": "following"}).json()["items"] == []


def test_curated_practice_series_preserves_order_and_hides_withdrawn_quizzes(
    syllabus_data, monkeypatch
):
    client, cycles, _, _, _ = syllabus_data
    quizzes = [
        item["quiz"] for item in client.get(
            "/v1/feed", params={"examCycleId": str(cycles[0])}
        ).json()["items"]
    ]
    ids = [quiz["id"] for quiz in quizzes]
    request = {
        "requestId": str(uuid.uuid4()), "cycleId": str(cycles[0]),
        "title": "  Practice set  ", "quizIds": ids,
    }
    assert client.post("/v1/admin/practice-series", json=request).status_code == 403
    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    assert client.post("/v1/admin/practice-series", json={
        **request, "quizIds": [ids[0], ids[0]],
    }).status_code == 422
    assert client.post("/v1/admin/practice-series", json={
        **request, "cycleId": str(cycles[1]),
    }).status_code == 422
    created = client.post("/v1/admin/practice-series", json=request)
    assert created.status_code == 201
    series = created.json()
    retry = client.post("/v1/admin/practice-series", json=request)
    assert retry.status_code == 200 and retry.json() == series
    assert client.post("/v1/admin/practice-series", json={
        **request, "title": "Different title",
    }).status_code == 409
    assert series["title"] == "Practice set"
    assert [quiz["id"] for quiz in series["quizzes"]] == ids
    assert "explanation" not in str(series).lower()
    assert client.get(f"/v1/exam-cycles/{cycles[0]}/practice-series").json()["items"] == [{
        "id": series["id"], "cycleId": str(cycles[0]),
        "title": "Practice set", "questionCount": 2,
    }]
    assert client.get(f"/v1/practice-series/{series['id']}").json() == series
    second_request = {**request, "requestId": str(uuid.uuid4()), "title": "Second"}
    assert client.post("/v1/admin/practice-series", json=second_request).status_code == 201
    first_page = client.get(
        f"/v1/exam-cycles/{cycles[0]}/practice-series", params={"limit": 1}
    ).json()
    second_page = client.get(f"/v1/exam-cycles/{cycles[0]}/practice-series", params={
        "limit": 1, "cursor": first_page["nextCursor"],
    }).json()
    assert {first_page["items"][0]["id"], second_page["items"][0]["id"]} == {
        request["requestId"], second_request["requestId"],
    }
    assert second_page["nextCursor"] is None
    with Session(get_engine(settings.database_url)) as session:
        user = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        author = User(
            firebase_uid="series-author", handle_normalized="series-author", state="ACTIVE",
        )
        session.add(author)
        session.flush()
        quiz = session.get(Quiz, uuid.UUID(ids[0]))
        quiz.author_id = author.id
        session.add(UserBlock(blocker_id=user.id, blocked_user_id=author.id))
        session.commit()
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    assert client.get(f"/v1/practice-series/{series['id']}").status_code == 404
    app.dependency_overrides.pop(optional_firebase_user)
    with Session(get_engine(settings.database_url)) as session:
        quiz = session.get(Quiz, uuid.UUID(ids[0]))
        quiz.visibility = "PRIVATE"
        session.commit()
    assert client.get(f"/v1/practice-series/{series['id']}").status_code == 404
    assert client.get(f"/v1/exam-cycles/{cycles[0]}/practice-series").json()["items"] == []


def test_concurrent_practice_series_publish_is_idempotent(syllabus_data, monkeypatch):
    client, cycles, _, _, _ = syllabus_data
    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    quizzes = client.get("/v1/feed", params={"examCycleId": str(cycles[0])}).json()["items"]
    request = {
        "requestId": str(uuid.uuid4()), "cycleId": str(cycles[0]),
        "title": "Concurrent set", "quizIds": [item["quiz"]["id"] for item in quizzes],
    }
    barrier = Barrier(2)

    def publish():
        barrier.wait()
        return client.post("/v1/admin/practice-series", json=request)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: publish(), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json() == responses[1].json()


@pytest.fixture
def timed_mock_data(syllabus_data, monkeypatch):
    client, cycles, _, _, _ = syllabus_data
    monkeypatch.setattr(settings, "timed_mocks_enabled", True)
    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    request = {
        "requestId": str(uuid.uuid4()), "cycleId": str(cycles[0]),
        "title": "Original practice mock", "durationSeconds": 60,
        "correctPoints": 200, "incorrectPenalty": 50, "rightsAttested": True,
        "questions": [
            {
                "stem": "Original question one?", "correctOptionId": "a",
                "explanation": "First explanation.",
                "options": [{"id": "a", "text": "Yes"}, {"id": "b", "text": "No"}],
            },
            {
                "stem": "Original question two?", "correctOptionId": "b",
                "explanation": "Second explanation.",
                "options": [{"id": "a", "text": "Up"}, {"id": "b", "text": "Down"}],
            },
        ],
    }
    return client, cycles, request


def test_timed_mock_publishing_privacy_and_feature_gate(timed_mock_data, monkeypatch):
    client, cycles, request = timed_mock_data
    monkeypatch.setattr(settings, "timed_mocks_enabled", False)
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 404
    assert client.get(f"/v1/exam-cycles/{cycles[0]}/timed-mocks").status_code == 404
    assert client.post(f"/v1/timed-mocks/{request['requestId']}/attempt").status_code == 404
    monkeypatch.setattr(settings, "timed_mocks_enabled", True)
    monkeypatch.setattr(settings, "moderator_firebase_uids", "")
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 403
    monkeypatch.setattr(settings, "moderator_firebase_uids", "test-user")
    assert client.post("/v1/admin/timed-mocks", json={
        **request, "rightsAttested": False,
    }).status_code == 422
    bad_question = {**request["questions"][0], "stem": "          x"}
    assert client.post("/v1/admin/timed-mocks", json={
        **request, "questions": [bad_question, request["questions"][1]],
    }).status_code == 422
    assert client.post("/v1/admin/timed-mocks", json={
        **request, "cycleId": str(cycles[2]),
    }).status_code == 404
    created = client.post("/v1/admin/timed-mocks", json=request)
    assert created.status_code == 201
    assert created.headers["cache-control"] == "private, no-store"
    assert "correctOptionId" not in created.text and "explanation" not in created.text
    replay = client.post("/v1/admin/timed-mocks", json=request)
    assert replay.status_code == 200 and replay.json() == created.json()
    assert client.post("/v1/admin/timed-mocks", json={
        **request, "correctPoints": 500,
    }).status_code == 409
    listing = client.get(f"/v1/exam-cycles/{cycles[0]}/timed-mocks")
    assert listing.json()["items"] == [created.json()]
    assert "correctOptionId" not in listing.text and "explanation" not in listing.text
    assert client.get(f"/v1/timed-mocks/{request['requestId']}").json() == created.json()


def test_timed_mock_resume_scoring_expiry_and_isolation(timed_mock_data, monkeypatch):
    client, _, request = timed_mock_data
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(timed_mocks, "now_utc", lambda: now)
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    started = client.post(path)
    assert started.status_code == 200
    data = started.json()
    assert data["status"] == "IN_PROGRESS" and data["revision"] == 0
    assert "correctOptionId" not in started.text and "explanation" not in started.text
    assert "score" not in data
    assert client.post(path).json() == data
    assert client.put(f"{path}/answers/0", json={
        "revision": 0, "optionId": "invalid", "flagged": False,
    }).status_code == 422
    assert client.put(f"{path}/answers/0", json={
        "revision": 0, "flagged": False,
    }).status_code == 422
    saved = client.put(f"{path}/answers/0", json={
        "revision": 0, "optionId": "a", "flagged": True,
    }).json()
    assert saved["revision"] == 1
    assert saved["questions"][0]["selectedOptionId"] == "a"
    assert saved["questions"][0]["flagged"] is True
    assert client.put(f"{path}/answers/1", json={
        "revision": 0, "optionId": "a", "flagged": False,
    }).status_code == 409
    assert client.get(path).json() == saved
    cleared = client.put(f"{path}/answers/0", json={
        "revision": 1, "optionId": None, "flagged": False,
    }).json()
    assert "selectedOptionId" not in cleared["questions"][0]
    assert cleared["questions"][0]["flagged"] is False
    saved = client.put(f"{path}/answers/0", json={
        "revision": 2, "optionId": "a", "flagged": True,
    }).json()
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-mock-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get(path).status_code == 404
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "test-user"}
    saved = client.put(f"{path}/answers/1", json={
        "revision": 3, "optionId": "a", "flagged": False,
    }).json()
    assert saved["revision"] == 4
    submitted = client.post(f"{path}/submit").json()
    assert submitted["status"] == "SUBMITTED"
    assert submitted["score"] == 150 and submitted["maximumScore"] == 400
    assert submitted["questions"][0]["correctOptionId"] == "a"
    assert submitted["questions"][1]["explanation"] == "Second explanation."
    assert client.post(f"{path}/submit").json() == submitted
    assert client.get("/v1/me/progress").json()["firstAttempts"] == 0
    with Session(get_engine(settings.database_url)) as session:
        assert session.scalar(select(TimedMockAttempt)).score == 150

    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-mock-user"}
    other = client.post(path).json()
    assert other["status"] == "IN_PROGRESS"
    monkeypatch.setattr(timed_mocks, "now_utc", lambda: now + timedelta(seconds=60))
    expired = client.put(f"{path}/answers/0", json={
        "revision": 0, "optionId": "a", "flagged": True,
    }).json()
    assert expired["status"] == "SUBMITTED" and expired["score"] == 0
    assert "selectedOptionId" not in expired["questions"][0]
    assert expired["submittedAt"] == other["deadlineAt"]


def test_concurrent_mock_start_has_one_attempt(timed_mock_data):
    client, _, request = timed_mock_data
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    barrier = Barrier(2)

    def start():
        barrier.wait()
        return client.post(path)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: start(), range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json()["startedAt"] == results[1].json()["startedAt"]
    with Session(get_engine(settings.database_url)) as session:
        assert len(session.scalars(select(TimedMockAttempt)).all()) == 1


def test_blocked_moderator_mock_is_not_accessible(timed_mock_data):
    client, _, request = timed_mock_data
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "mock-learner"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    assert client.post(path).status_code == 200
    with Session(get_engine(settings.database_url)) as session:
        moderator = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        learner = session.scalar(select(User).where(User.firebase_uid == "mock-learner"))
        session.add(UserBlock(blocker_id=learner.id, blocked_user_id=moderator.id))
        session.commit()
    assert client.get(path).status_code == 403
    assert client.post(path).status_code == 403
    assert client.put(f"{path}/answers/0", json={
        "revision": 0, "optionId": "a", "flagged": False,
    }).status_code == 403
    assert client.post(f"{path}/submit").status_code == 403


def test_concurrent_mock_saves_do_not_overwrite_each_other(timed_mock_data):
    client, _, request = timed_mock_data
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    assert client.post(path).status_code == 200
    barrier = Barrier(2)

    def save(index):
        barrier.wait()
        return client.put(f"{path}/answers/{index}", json={
            "revision": 0, "optionId": "a", "flagged": False,
        })

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(save, [0, 1]))
    assert sorted(result.status_code for result in results) == [200, 409]
    latest = client.get(path).json()
    assert latest["revision"] == 1
    assert sum("selectedOptionId" in item for item in latest["questions"]) == 1


def test_mock_save_and_submit_are_serialized(timed_mock_data):
    client, _, request = timed_mock_data
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    assert client.post(path).status_code == 200
    barrier = Barrier(2)

    def mutate(save):
        barrier.wait()
        if save:
            return client.put(f"{path}/answers/0", json={
                "revision": 0, "optionId": "a", "flagged": False,
            })
        return client.post(f"{path}/submit")

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(mutate, [True, False]))
    assert [result.status_code for result in results] == [200, 200]
    final = client.get(path).json()
    selected = final["questions"][0].get("selectedOptionId")
    assert (selected, final["score"]) in {(None, 0), ("a", 200)}
    assert client.post(f"{path}/submit").json()["score"] == final["score"]


def test_mock_rechecks_deadline_after_waiting_for_lock(timed_mock_data, monkeypatch):
    client, _, request = timed_mock_data
    clock = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    monkeypatch.setattr(timed_mocks, "now_utc", lambda: clock[0])
    assert client.post("/v1/admin/timed-mocks", json=request).status_code == 201
    path = f"/v1/timed-mocks/{request['requestId']}/attempt"
    assert client.post(path).status_code == 200
    engine = get_engine(settings.database_url)
    waiting = Event()
    with Session(engine) as session:
        if engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
            original = timed_mocks.lock_transaction

            def signal_then_lock(target):
                waiting.set()
                original(target)

            monkeypatch.setattr(timed_mocks, "lock_transaction", signal_then_lock)
        else:
            session.scalar(select(TimedMockAttempt).with_for_update())
            original_attempt = timed_mocks.locked_attempt

            def signal_then_get_attempt(target, mock_id, user_id):
                waiting.set()
                return original_attempt(target, mock_id, user_id)

            monkeypatch.setattr(timed_mocks, "locked_attempt", signal_then_get_attempt)
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(client.put, f"{path}/answers/0", json={
                "revision": 0, "optionId": "a", "flagged": False,
            })
            assert waiting.wait(timeout=5)
            clock[0] += timedelta(seconds=60)
            session.commit()
            response = result.result(timeout=10)
    assert response.status_code == 200
    assert response.json()["status"] == "SUBMITTED"
    assert response.json()["score"] == 0
    assert "selectedOptionId" not in response.json()["questions"][0]


def test_following_feed_intersects_exam_and_attempt_filters(syllabus_data):
    client, cycles, _, nodes, _ = syllabus_data
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    quiz = client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(nodes[0]),
    }).json()["items"][0]["quiz"]
    with Session(get_engine(settings.database_url)) as session:
        topic = Topic(slug="social-topic", name="Social topic", active=True)
        session.add(topic)
        session.flush()
        session.add(QuestionTopic(
            question_version_id=uuid.UUID(quiz["questionVersionId"]), topic_id=topic.id
        ))
        session.commit()
        topic_id = topic.id
    assert client.put(f"/v1/topics/{topic_id}/follow").status_code == 204
    params = {"scope": "following", "examCycleId": str(cycles[0])}
    assert len(client.get("/v1/feed", params=params).json()["items"]) == 1
    assert client.get("/v1/feed", params={**params, "nodeId": str(nodes[1])}).json()["items"] == []
    assert client.post(f"/v1/quizzes/{quiz['id']}/attempt", json={
        "questionVersionId": quiz["questionVersionId"], "optionId": "b",
        "idempotencyKey": "following-exam-test",
    }).status_code == 200
    assert len(client.get("/v1/feed", params={**params, "mode": "incorrect"}).json()["items"]) == 1
    assert client.get("/v1/feed", params={**params, "mode": "unattempted"}).json()["items"] == []


def test_exam_progress_counts_unmapped_topics_and_shared_attempts_privately(syllabus_data):
    client, cycles, _, nodes, _ = syllabus_data
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    before = client.get(f"/v1/me/exams/{cycles[0]}/dashboard")
    assert before.headers["cache-control"] == "private, no-store"
    assert before.json()["eligibleTopics"] == 3
    assert before.json()["coveredTopics"] == 0
    assert [topic["mappedQuestions"] for topic in before.json()["topics"]] == [1, 1, 0]
    feed = client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(nodes[0]),
    }).json()
    quiz = feed["items"][0]["quiz"]
    response = client.post(f"/v1/quizzes/{quiz['id']}/attempt", json={
        "questionVersionId": quiz["questionVersionId"], "optionId": "a",
        "idempotencyKey": "exam-progress-test",
    })
    assert response.status_code == 200
    dashboard = client.get(f"/v1/me/exams/{cycles[0]}/dashboard").json()
    assert (dashboard["eligibleTopics"], dashboard["coveredTopics"]) == (3, 1)
    assert (dashboard["firstAttempts"], dashboard["correct"]) == (1, 1)
    assert dashboard["topics"][2]["accuracyPercent"] is None
    other_exam = client.get(f"/v1/me/exams/{cycles[1]}/dashboard").json()
    assert (other_exam["coveredTopics"], other_exam["firstAttempts"]) == (1, 1)
    shared = client.get("/v1/feed", params={"examCycleId": str(cycles[1])}).json()
    assert shared["items"][0]["attempt"]["attemptId"] == response.json()["attemptId"]
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "another-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get(f"/v1/me/exams/{cycles[0]}/dashboard").json()["firstAttempts"] == 0


def test_incorrect_feed_is_private_and_respects_exam_and_topic(syllabus_data):
    client, cycles, _, nodes, _ = syllabus_data
    assert client.get("/v1/feed?mode=incorrect").status_code == 401
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "test-user"}
    for index, (node, option) in enumerate(((nodes[0], "b"), (nodes[1], "a"))):
        feed = client.get("/v1/feed", params={
            "examCycleId": str(cycles[0]), "nodeId": str(node),
        }).json()
        quiz = feed["items"][0]["quiz"]
        response = client.post(f"/v1/quizzes/{quiz['id']}/attempt", json={
            "questionVersionId": quiz["questionVersionId"], "optionId": option,
            "idempotencyKey": f"incorrect-filter-{index}",
        })
        assert response.status_code == 200
    result = client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "mode": "incorrect",
    })
    assert result.headers["cache-control"] == "private, no-store"
    assert len(result.json()["items"]) == 1
    assert result.json()["items"][0]["attempt"]["correct"] is False
    assert len(client.get("/v1/feed?mode=incorrect").json()["items"]) == 2
    assert client.get("/v1/feed", params={
        "examCycleId": str(cycles[0]), "nodeId": str(nodes[1]), "mode": "incorrect",
    }).json()["items"] == []
    assert len(client.get("/v1/feed", params={
        "examCycleId": str(cycles[1]), "mode": "incorrect",
    }).json()["items"]) == 1
    app.dependency_overrides[require_firebase_user] = lambda: {"uid": "other-user"}
    app.dependency_overrides[optional_firebase_user] = lambda: {"uid": "other-user"}
    assert client.post("/v1/me/bootstrap").status_code == 200
    assert client.get("/v1/feed?mode=incorrect").json()["items"] == []


def test_syllabus_approval_and_single_current_version_are_enforced(syllabus_data):
    _, cycles, _, _, _ = syllabus_data
    now = datetime.now(timezone.utc)
    with Session(get_engine(settings.database_url)) as session:
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        version = SyllabusVersion(
            cycle_id=cycles[0], version_number=2, scope="Test",
            is_complete=False, is_current=True, review_state="APPROVED",
            source_url="https://example.org/", source_sha256="b" * 64,
            verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
        )
        session.add(version)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        version = SyllabusVersion(
            cycle_id=cycles[0], version_number=2, scope="Test",
            is_complete=False, is_current=False, review_state="APPROVED",
            source_url=None, source_sha256="b" * 64,
            verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
        )
        session.add(version)
        with pytest.raises(IntegrityError):
            session.commit()


def test_pilot_publication_uses_shared_questions_and_refuses_overwrite(quiz_client, monkeypatch):
    client, _, _ = quiz_client
    seed_exam_tracks()
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(publish_practice_pilot, "verify_sources", lambda: {
        slug: now for slug, *_ in publish_practice_pilot.SOURCES
    })
    with Session(get_engine(settings.database_url)) as session:
        reviewer = session.scalar(select(User).where(User.firebase_uid == "test-user"))
        reviewer_id = reviewer.id
        cycle_ids = []
        for slug, key, *_ in publish_practice_pilot.SOURCES:
            track = session.scalar(select(ExamTrack).where(ExamTrack.slug == slug))
            cycle = ExamCycle(
                id=uuid.uuid4(), track_id=track.id, cycle_key=key, title=key,
                status="ANNOUNCED", review_state="APPROVED", timezone="Asia/Kolkata",
                date_precision="UNKNOWN", source_url="https://example.org/",
                verified_at=now, reviewed_by=reviewer.id, reviewed_at=now,
            )
            cycle_ids.append(cycle.id)
            session.add(cycle)
        session.commit()
    publish_practice_pilot.publish(reviewer_id)
    feeds = [
        client.get("/v1/feed", params={"examCycleId": str(cycle_id)}).json()
        for cycle_id in cycle_ids
    ]
    assert all(len(feed["items"]) == 2 for feed in feeds)
    assert {item["quiz"]["questionId"] for item in feeds[0]["items"]} == {
        item["quiz"]["questionId"] for item in feeds[1]["items"]
    }
    with pytest.raises(ValueError, match="already exists"):
        publish_practice_pilot.publish(reviewer_id)
