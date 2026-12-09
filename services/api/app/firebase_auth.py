from functools import lru_cache
from typing import Optional

import firebase_admin
from fastapi import Header, HTTPException
from firebase_admin import auth, credentials
from google.auth.credentials import AnonymousCredentials

from app.config import settings


class VerificationOnlyCredential(credentials.Base):
    def get_credential(self) -> AnonymousCredentials:
        return AnonymousCredentials()


@lru_cache(maxsize=1)
def get_firebase_app() -> firebase_admin.App:
    if firebase_admin._apps:
        return firebase_admin.get_app()
    credential = (
        VerificationOnlyCredential()
        if settings.firebase_verification_only
        else credentials.ApplicationDefault()
    )
    return firebase_admin.initialize_app(
        credential, options={"projectId": settings.firebase_project_id}
    )


def require_firebase_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")

    token = authorization.removeprefix("Bearer ").strip()
    try:
        return auth.verify_id_token(token, app=get_firebase_app())
    except auth.InvalidIdTokenError as error:
        raise HTTPException(status_code=401, detail="invalid or expired Firebase token") from error
