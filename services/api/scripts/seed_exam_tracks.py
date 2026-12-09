import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_engine
from app.models import ExamAuthority, ExamTrack

NAMESPACE = uuid.UUID("cc6d62fa-3ea5-40c3-85e0-72f7690c13b4")

# Track identities and authority links are from the official NTA and TNPSC sites.
PILOT_TRACKS = (
    (
        "ugc-net",
        "National Testing Agency",
        "https://ugcnet.nta.ac.in/",
        "UGC NET - English and Paper 1",
        ["UGC NET", "National Eligibility Test", "NET English"],
    ),
    (
        "tnpsc-group-iv",
        "Tamil Nadu Public Service Commission",
        "https://tnpsc.gov.in/english/",
        "TNPSC - Group IV",
        ["TNPSC", "Group 4", "Combined Civil Services Examination IV"],
    ),
)


def seed() -> None:
    with Session(get_engine(settings.database_url)) as session:
        for slug, authority_name, official_url, title, aliases in PILOT_TRACKS:
            authority_id = uuid.uuid5(NAMESPACE, f"{slug}-authority")
            track_id = uuid.uuid5(NAMESPACE, f"{slug}-track")
            authority = session.get(ExamAuthority, authority_id)
            if authority is None:
                session.add(ExamAuthority(
                    id=authority_id, name=authority_name, country="IN",
                    official_url=official_url, active=True,
                ))
                session.flush()
            track = session.get(ExamTrack, track_id)
            if track is not None:
                if track.authority_id != authority_id:
                    raise ValueError(f"Pilot track {slug} is linked to a different authority")
                continue
            if session.scalar(select(ExamTrack).where(ExamTrack.slug == slug)) is not None:
                raise ValueError(f"Pilot track slug {slug} is already in use")
            session.add(ExamTrack(
                id=track_id, authority_id=authority_id, slug=slug, title=title,
                aliases=aliases, languages=[], audience_scope="ADULT", status="PUBLISHED",
            ))
        session.commit()


if __name__ == "__main__":
    seed()
