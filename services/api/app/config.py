from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://socialquiz:local-only@localhost:5432/socialquiz"
    )
    firebase_project_id: str = "demo-social-quiz"
    firebase_verification_only: bool = False
    moderator_firebase_uids: str = ""
    timed_mocks_enabled: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

