from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.bookmarks import router as bookmarks_router
from app.api.comments import router as comments_router
from app.api.creator_studio import router as creator_studio_router
from app.api.creators import router as creators_router
from app.api.exams import router as exams_router
from app.api.feed import router as feed_router
from app.api.guidelines import router as guidelines_router
from app.api.health import router as health_router
from app.api.me import router as me_router
from app.api.practice_series import router as practice_series_router
from app.api.quizzes import router as quizzes_router
from app.api.social import router as social_router
from app.api.syllabuses import router as syllabuses_router
from app.api.timed_mocks import router as timed_mocks_router
from app.api.topics import router as topics_router

app = FastAPI(
    title="Social Quiz API",
    version="0.1.0",
    description="API for a knowledge-first social quiz and exam practice platform.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)
app.include_router(health_router, prefix="/v1")
app.include_router(exams_router, prefix="/v1")
app.include_router(bookmarks_router, prefix="/v1")
app.include_router(comments_router, prefix="/v1")
app.include_router(creators_router, prefix="/v1")
app.include_router(creator_studio_router, prefix="/v1")
app.include_router(feed_router, prefix="/v1")
app.include_router(guidelines_router, prefix="/v1")
app.include_router(me_router, prefix="/v1")
app.include_router(practice_series_router, prefix="/v1")
app.include_router(quizzes_router, prefix="/v1")
app.include_router(syllabuses_router, prefix="/v1")
app.include_router(timed_mocks_router, prefix="/v1")
app.include_router(topics_router, prefix="/v1")
app.include_router(social_router, prefix="/v1")

