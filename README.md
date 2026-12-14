# Social Quiz Platform

Monorepo for a knowledge-first social quiz platform with a configurable
competitive-exam practice track. This repository starts with the blueprint's
M0 foundation; the public product name and production identifiers remain
unconfirmed.

## Current status

This is a local development preview, not a finished or deployed product.
Firebase Authentication can use a real development project, but the web
server, API, and PostgreSQL currently run locally. No Cloud Run or Cloud SQL
deployment is configured here.
See the [product roadmap](docs/roadmap.md) for the blueprint-aligned checklist
of completed work, remaining milestones, and acceptance tests.

The web preview supports sign-in, sign-out, a database-backed sample-question
feed, saved first attempts, and a private first-attempt summary. The mobile
app loads the answer-safe public quiz feed with refresh and pagination and now
supports email/password sign-in, account bootstrap, durable first-answer
submission, explanation/restored-result display, account-scoped quiz likes and
bookmarks, and spoiler-safe discussions with guideline acceptance, retry-safe
comment posting, one-level replies, and quiz/comment reporting. The exam
catalogue and private follow/unfollow goals have been started, with two
selected pilot tracks.
The current local database has reviewed TNPSC Group IV 2027 and UGC NET December
2026 English cycles; the TNPSC examination date is tentative.
Exam-filtered practice now has a reviewed, two-topic pilot for percentages and
number series, with two original questions shared across the two cycles.
This is not a complete syllabus or question bank. Topic following, a
topic-based Following feed, quiz likes, and private quiz bookmarks are available
as an initial social slice. Spoiler-gated quiz discussions, one-level replies,
community-guideline acceptance, reporting, blocking, and a moderator report
queue API are also available as a local-preview slice. Creator follows,
reviewed notice history, and a basic question editorial workflow are
implemented. Consent, age eligibility, production moderation operations, and
cloud infrastructure are not yet implemented. In particular, the preview
does not enforce the blueprint's terms and
age-eligibility requirement and is not suitable for public release.

Comment creation and edits are each limited to 10 per account in a rolling
10 minutes, and new reports to 10 per account in a rolling hour. An edit that
matches the current comment text and existing-report retries do not consume
another quota slot. Limit responses include HTTP 429 and `Retry-After`; the
web discussion shows the error. These preliminary account-based limits do not
protect other writes or against multiple accounts. Comment responses include an
`editRevision`; the web app sends it as `expectedRevision` when editing and
preserves the draft if a stale edit returns 409. A retry of the immediately
preceding successful edit is safe if the text still matches. For compatibility,
API clients that omit `expectedRevision` remain last-write-wins; they must
adopt revisions for conflict protection. Deploy the migration and API before
the updated web app. Comment creation accepts an optional UUID `idempotencyKey`:
the same account and request return the existing visible comment with HTTP 200
without using another quota slot; changed requests and removed comments return
409. The API retains a request fingerprint until the comment is deleted or
removed. Legacy requests without a key remain non-idempotent. The web app
stores only the retry key and a fingerprint in the tab's session storage. If
a response is lost, retry the same text and reply target in that tab, including
after a reload. Check the discussion before discarding a pending retry or
closing the tab; its retry information is not kept across browser sessions.

Exam cycles also link to moderator-curated untimed practice series. A moderator
can select reviewed, exam-mapped questions in order and publish a series from
the cycle's series page. No series is published automatically. Questions
remain individual quiz posts, and their existing first attempts are preserved.
An opt-in timed-mock preview lets moderators author separate private question
snapshots; it is disabled by default and is not a proctored exam system.

The intended deployment remains the blueprint's Next.js web and FastAPI
modular monolith on separate Cloud Run services, with Cloud SQL PostgreSQL and
Firebase Authentication. Paid provisioning requires owner approval of the
region, budget, and cloud access.

## Repository layout

- `apps/web`: responsive Next.js web app
- `apps/mobile`: Expo / React Native app
- `services/api`: FastAPI API, PostgreSQL schema and Alembic migrations
- `packages/api-client`: shared TypeScript API client
- `packages/design-tokens`: shared visual tokens
- `docs/adr`: architecture decisions

## Local development

Requirements: Node.js 24, Python 3.9+, `uv`, and Docker Compose.

1. Copy `.env.example` to `.env` if you want to run the API directly on the host.
   The Next.js app reads its Firebase Web settings and `NEXT_PUBLIC_API_BASE_URL`
   from `apps/web/.env.local`; do not commit that file.
2. Start the local database, Firebase Auth emulator, and API:

   ```sh
   docker compose up --build
   ```

3. Check API health at `http://localhost:8000/v1/health/live` and interactive
   OpenAPI docs at `http://localhost:8000/docs`.
4. Install and start the web app:

   ```sh
   npm install
   npm run dev:web
   ```
5. Start the Expo app with `npm run dev:mobile`.

Set `EXPO_PUBLIC_API_BASE_URL` in `apps/mobile/.env.local` to the API's `/v1`
base URL before starting Expo. Use `http://localhost:8000/v1` for the iOS
simulator, `http://10.0.2.2:8000/v1` for the Android emulator, or the
development computer's LAN IP for a physical device. This public URL is not a
secret.

Set the matching public Firebase Web settings as `EXPO_PUBLIC_FIREBASE_*`
variables in `apps/mobile/.env.local`. For the local emulator, also set
`EXPO_PUBLIC_FIREBASE_AUTH_EMULATOR_HOST` to `localhost` on iOS,
`10.0.2.2` on Android emulators, or the development computer's LAN IP for
physical devices. Firebase client settings are not secrets.

Compose defaults to the Firebase Auth emulator. If the web app uses a real
Firebase project instead, run the API without `FIREBASE_AUTH_EMULATOR_HOST`
and set `FIREBASE_PROJECT_ID` to that project's ID; the client and API must
use the same project. Never use a production Firebase project for local
development.

For local development with a real Firebase development project, set
`FIREBASE_VERIFICATION_ONLY=true` in the API environment to verify signed ID
tokens without privileged Google credentials. This mode cannot perform
privileged Firebase Admin operations. Otherwise configure Application Default
Credentials; never commit service-account credentials.

The seed command creates four clearly labelled demo questions, not reviewed
editorial content. It is idempotent and preserves existing attempts:

```sh
cd services/api
uv sync
uv run python -m scripts.seed
```

The feed at `GET /v1/feed` returns public questions; signed-in users can filter
all, unattempted, completed, or incorrect-first-answer questions and see their
own saved results. The incorrect filter supports exam and topic selections; it
does not yet offer revision attempts.
The Exams page searches by exam or authority and filters by country code,
reviewed cycle status, or followed cycles. Filtering happens before pagination;
the followed-cycles catalogue requires sign-in and is private.
The Topics page lets signed-in users follow and unfollow active social topics.
The Following feed (`scope=following`) combines questions mapped to followed
topics with public quizzes from followed creators, deduplicates by logical
question, and can be combined with exam and attempt filters. Signed-in users
can like and unlike a quiz; counts and the current
user's like state are returned with feed items. Likes are unique per user and
quiz post. Users can privately save or unsave quizzes and browse a paginated
Saved list; bookmark state is user-specific and saved quiz responses exclude
answer keys and explanations.

Quiz cards and discussion authors link to pseudonymous public creator profiles.
Signed-in learners can follow or unfollow creators. Profiles expose only a
pseudonymous label and public quiz/follower counts, not Firebase identifiers or
email addresses. Signed-in creators can write private single-choice drafts,
provide source and rights information, select social topics, propose reviewed
exam-syllabus leaf topics, and submit them for editorial review.
Only allowlisted moderators can approve or reject a submission; approval makes
the quiz and its social topics public. Exam mappings are published only when
explicitly selected by the moderator and still valid in a current public
syllabus. Rejection preserves the review note and proposed categories for a
separately versioned revision. Approved versions cannot be edited through the
creator API. Scheduling, withdrawal, and published-content
corrections are not implemented.

Public quizzes have stable `/quizzes/<id>` share pages. Previews and Open Graph
metadata use the answer-safe public quiz response, and the practice link opens
that exact quiz; private drafts are not shareable. The share action uses the
Web Share API where available and otherwise copies the link.

Discussion counts are visible before answering, but comment text and replies
are returned only after the signed-in learner records a graded first attempt.
Posting also requires acceptance of the current community guidelines. Comments
are plain text with a 1,000-character limit and one reply level; authors can
edit or delete their own comments. Quiz, comment, and learner reports are
available, and blocks hide learners from one another in applicable feeds and
discussions. Set `MODERATOR_FIREBASE_UIDS` to a comma-separated allowlist of
Firebase UIDs to enable the local moderation queue; it is empty by default.
The creator review screen is at `/moderation/creator-submissions` and is
restricted by the same allowlist. Comment rate limiting, exam-goal
personalization, and the blueprint's ranking system remain future work. The
first topics contain labelled samples and reviewed pilot questions only.
Initialize or refresh those development mappings after seeding the samples or
publishing the pilot:

```sh
cd services/api
uv run alembic upgrade head
uv run python -m scripts.seed_social_topics
```

The command only maps known development question versions; it does not review
or publish content. Re-run it if the pilot is published after topic setup.

Timed mocks require migration `0015_timed_mocks` and
`TIMED_MOCKS_ENABLED=true` in the API environment, plus an allowlisted
moderator. Compose reads both settings from the environment or root `.env`.
The moderator enters original or licensed single-choice questions and attests
the rights before publication. Each published snapshot is immutable; its
questions are separate from public quiz posts. A learner gets one attempt per
mock, with a server-owned deadline, saved answers and flags. Correct answers
earn the configured points, incorrect answers incur the configured penalty,
and unanswered questions score zero. Scores and explanations are released
after submission or expiry; an expired attempt is finalized on its next
access. Mock attempts do not change individual quiz first attempts.
The API expresses points and scores as integer hundredths (100 = 1 point).

This is an unproctored local preview: a learner can submit early and share
released answers. Independent content review, withdrawal/correction, ranking,
operational controls, mobile support, and production release remain pending.
No timed mocks are published automatically.

`GET /v1/me/progress` returns private all-time first-attempt counts and
accuracy, including demo attempts. The quiz records one first attempt per user
and question version. It restores that result after a refresh; subsequent
answers are not revision attempts. An idempotency key may only be reused for
the same submission. Personalized responses are marked `private, no-store`.

The exam catalogue is at `/exams`. Its API lists published adult-focused tracks
and reviewed cycles; cycles require a source, verification time, and reviewer
before publication. Dates may be unknown and are never inferred. Signed-in
users can follow or unfollow available cycles through `/v1/me/exam-goals`.
Dates are labeled tentative, confirmed, or certainty unverified; existing
dates are not assumed confirmed. The current TNPSC cycle cites the
[official annual planner](https://tnpsc.gov.in/English/annual_planner.html),
and the UGC NET English cycle cites the
[official subject schedule](https://nta.ac.in/Download/Notice/Notice_20261119125453.pdf).
The cycles record source checksums and reviewers and must be checked for updates.
The optional `uv run python -m scripts.seed_exam_tracks` command adds the
selected UGC NET and TNPSC Group IV track names and authority links, without
cycles or dates; the reviewed local cycles are not part of this seed. Editorial
review is needed before cycles can be published.
General aptitude is a practice area, not an official exam.

The practice page can filter by reviewed cycle and topic. Its private exam
dashboard reports counts for eligible topics in the currently selected
syllabus version, including topics with no mapped questions; partial syllabuses
are explicitly labeled and the counts do not represent mastery. A shared
question's first attempt is reused across exam views. The local pilot is
limited to two topics and two original questions; it is not seeded by the
track command. The source-checked
`scripts.publish_practice_pilot` command is a one-time publication tool: it
requires an explicitly reviewed pilot and authenticated reviewer ID, refuses
to overwrite existing syllabuses, and stops if either official source changes.
The source links are the [UGC NET Paper I syllabus](https://ugcnetonline.in/showPdf.php?p1=NTA_All_R_Syllabus/00-Paper-I/Paper-I_English.pdf)
and [TNPSC Group IV syllabus](https://tnpsc.gov.in/static_pdf/syllabus/496_Group%20IV%20Syllabus.pdf).
There is no general editorial interface or automated syllabus-update workflow.

## API checks

```sh
cd services/api
uv sync --extra dev
uv run python -m scripts.export_openapi
uv run ruff check .
uv run pytest
uv run alembic upgrade head
uv run alembic check
```

The drift check preserves the historical indexes and nullable quiz publication
timestamp. PostgreSQL may merge the topic-follow unique constraint into the
equivalent composite primary key; the check ignores it only when that primary
key actually exists with the same columns.

The API liveness check does not require the database. Readiness reports
unavailable until PostgreSQL can answer a query. The canonical question
identity decision is recorded in
[`docs/adr/0001-canonical-question-identity.md`](docs/adr/0001-canonical-question-identity.md).
Regenerate the TypeScript OpenAPI types from the repository root with
`npm run generate --workspace @social-quiz/api-client`.

Quiz tests use temporary SQLite databases by default. To run them against
PostgreSQL, set `QUIZ_TEST_DATABASE_URL` to an empty, dedicated test database.
The tests create and drop tables in that database; never use a shared database.

