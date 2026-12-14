# Product roadmap and completion checklist

**Status snapshot:** 2026-12-10

**Product source:** `Social_Quiz_Platform_AI_Agent_Blueprint_v1_1.pdf`, especially
pages 33–48. Version 1.1 supersedes conflicting milestone order in version 1.0.

This is the working checklist for the product, not a promise of release dates.
Update the boxes when implementation and its acceptance evidence are complete.

## Status key

- `[x]` Implemented and locally verified; this does not imply production readiness.
- `[~]` Partially implemented; the listed acceptance gaps remain.
- `[ ]` Not implemented.
- `Deferred` Intentionally out of the current delivery scope; revisit only if
  the product decision changes.

## Product and architecture at a glance

QuizSway is intended to be a social network whose main post is an answerable
quiz. People discover quizzes in a shared feed, follow topics and creators,
answer questions, learn from reviewed explanations, discuss and share posts,
and optionally use exam preparation as a feed filter. Exam goals are not a
replacement for the social feed.

The intended shared product is a responsive web app and Android app backed by
one identity, one question repository, and a FastAPI modular monolith. The
current codebase has a Next.js web app, FastAPI API, PostgreSQL schema, Firebase
Authentication integration, generated API client, and a static Expo/React
Native shell. These services currently run locally; the repository does not
configure a production cloud deployment.

## What is implemented

### Foundation and quiz vertical slice

- [x] Monorepo structure for web, mobile, API, shared API client, and design
  tokens; accepted ADR for canonical, versioned question identity.
- [x] Local PostgreSQL/Docker development, Alembic migrations, seed scripts,
  API health/readiness endpoints, and GitHub CI for API and web checks.
- [x] Firebase sign-in/sign-out, API token verification, account bootstrap,
  and signed-in identity in the web interface.
- [x] Database-backed quiz feed with answer-safe public payloads.
- [x] Server-graded, durable first attempts; idempotent retries; saved results
  after reload; explanations after answering; private progress summary.
- [x] Feed filters for all, unattempted, completed, and incorrect first
  attempts. Existing first-attempt history is preserved.
- [x] API contract and TypeScript client generation are part of the CI checks.

### Exam practice, early social, and safety slices

- [x] Exam authorities, tracks, reviewed cycles, official-source references,
  date certainty, and private cycle follow/unfollow.
- [x] Exam discovery filters by search, country code, cycle status, and followed
  cycles before pagination. Followed results are private and account-scoped.
- [x] Versioned, explicitly partial syllabus pilot with reviewed topic
  mappings; exam/topic-filtered feed and a private topic progress dashboard.
- [x] Social topic discovery/follows, dedicated topic feeds, and topic/exam
  labels on quiz cards. Exam pages link directly to filtered practice.
- [x] Creator drafts can select social topics and propose reviewed syllabus
  leaves. Moderators explicitly approve exam mappings, which are rechecked
  against the current public syllabus before publication.
- [x] Per-quiz-post likes and private bookmarks/Saved list.
- [x] Pseudonymous public creator profiles and idempotent creator follows;
  Following includes quizzes from followed creators, topics, and public
  reviewed exam mappings.
- [x] Spoiler-safe discussion counts; comment bodies unlock after a graded
  attempt. Guidelines acceptance, plain-text comments, one reply level,
  author edit/delete, reporting, blocking, and moderator queue API exist.
- [x] Preliminary per-account rolling limits for comment creation and edits
  and report creation, including concurrency checks on PostgreSQL.
- [x] Optional account-scoped comment creation keys prevent duplicate posts on
  retries. Web retries survive a reload in the same tab without storing the
  comment text; legacy unkeyed clients and closed tabs cannot retry safely.
- [x] The web app uses optimistic comment edit revisions to reject stale
  changes while retaining the unsaved draft. Legacy API clients that omit the
  optional revision still use last-write-wins behavior.
- [x] API regression coverage and web/API checks were run for these slices.

### Important current limits

- [~] The reviewed exam pilot is deliberately small: two selected tracks,
  partial syllabuses and a small set of reviewed questions. It is not complete
  syllabus coverage or the blueprint's proposed pilot bank.
- [~] Creator drafts and moderator approval/rejection now work for single
  questions. Scheduling, withdrawal, published corrections, and batch imports
  remain unimplemented. Topic and exam selections depend on available reviewed
  catalogue data; no new content is automatically published.
- [~] Reporting/blocking has API and learner UI support, and a moderator report
  queue can resolve reports/remove comments. Audit history, assignment,
  appeals, broader moderation actions, and staffed operations remain.
- [~] The mobile app fetches the shared answer-safe quiz feed with
  refresh, pagination, and loading/error/empty states. It supports persistent
  email/password sign-in, account bootstrap, saved first-answer submission,
  explanation display, restored attempts, likes, and private bookmarks.
  Spoiler-safe comment reading, guideline-gated idempotent creation, one-level
  replies, and quiz/comment reporting are also implemented.
  Moderation controls, follows, and other social features remain pending.
- [ ] No production hosting, recurring database backup/PITR, public launch,
  account deletion/export workflow, full editorial CMS, or release approval
  has been completed.
- [~] Public quizzes have answer-safe web share pages and exact-quiz practice
  links; native app/deep links, crawler-level preview verification, search
  landing-page strategy, and campaign attribution remain.

## Milestones and remaining work

The blueprint's v1.1 sequence is M0 foundation, M1 social quiz slice, M2 exam
core, M3 editorial and social safety, M4 release readiness, M5 pilot/public
launch, then optional M6/P1 capabilities. M0–M5 are dependencies, not calendar
dates.

### M0 — Foundation `[~]`

**Already in place:** repository, architecture decision record, local database
and migrations, Firebase integration, API health, OpenAPI client, seed data,
and CI.

- [x] Maintain a single shared question identity/version model and keep answer
  keys out of public API DTOs.
- [x] Run API, web, generated-client, migration upgrade, and model/schema drift
  checks in CI.
- [ ] Record final product identity choices: brand/domain and Android package
  ID. Current names are placeholders.
- [ ] Record the launch audience decision and constraints. The current exam
  content is adult-focused, but the audience/age policy has not been through
  the required policy review.
- [ ] Establish a source-of-truth decision log for product and release gates;
  keep the selected initial tracks (UGC NET English/Paper I, TNPSC Group IV,
  and general aptitude practice) distinct from later expansion.

**Exit evidence:** reproducible local setup; CI green; schema and API contract
current; product identity and initial audience/launch constraints documented.

### M1 — Social quiz slice `[~]`

**Already in place:** Firebase identity, answer-safe feed, first-attempt
grading, saved result, explanation, idempotency, and a basic private progress
summary.

- [x] Protect a first answer transactionally and return the same result for a
  valid retry.
- [x] Restore saved first-attempt results and filter attempted/unattempted/
  incorrect questions.
- [ ] Finish explicit end-to-end evidence for valid, expired, and wrong-project
  Firebase tokens; guest access to protected routes; and answer-key/comment
  body absence in both API output and rendered HTML/metadata.
- [ ] Verify first-attempt restore across a second browser/device session and
  exercise concurrent duplicate submissions against PostgreSQL.
- [ ] Complete dashboard fixture coverage for accuracy, zero-attempt and
  timezone behavior. Do not label progress as mastery.
- [ ] Implement and test streak/XP rules if retained in the P0 product; do not
  award duplicate XP for retries, overlapping exam views, or corrected
  questions. The current app does not expose a streak or XP system.
- [ ] Keep public/exam questions answer-safe and source-backed as the question
  bank grows.
- [ ] Expand practice content only through reviewed, rights-cleared original
  questions and verified mappings.
- [ ] Document operational behavior for first-attempt corrections without
  silently rewriting a learner's historical answer.

**Deferred by current product preference:** repeat/revision attempts are not
part of the current attempt model. The first submitted answer remains the
durable result. Revisit a revision queue or adaptive revision only as a
separately scoped product decision; do not silently make repeated submissions
overwrite first attempts.

### M2 — Exam core and social discovery `[~]`

**Already in place:** catalogue/search, selected tracks and reviewed cycles,
private exam goals, date certainty, partial versioned syllabus pilot, topic
mapping, exam/topic filters, social topic follows, creator follows/profiles,
Following feed, likes, and bookmarks.

Dedicated social topic pages filter quiz posts; cards link to their active
topics and approved public exam cycles. Following also includes reviewed
quizzes mapped to followed exam cycles.

- [x] Add moderator-curated, ordered, untimed exam practice series. Series
  contain reviewed questions mapped to the selected current syllabus; opening
  a question uses its existing quiz and preserves its first attempt. A series
  is unavailable if one of its quiz posts is withdrawn.
- [ ] Populate practice series through moderator review. No series is
  automatically published when the feature is installed.
- [~] Verified notice snapshots now retain source URL, publication date,
  retrieval/check timestamps, checksum, date certainty, moderator reviewer, and
  correction reason. The migration preserves existing approved-cycle evidence; public
  history hides draft cycles. Establish source-check cadence and verify old
  records against their original notices.
- [~] Lifecycle statuses can be recorded through the moderator workflow, with
  old dates/statuses retained in history and a correction reason required for
  changes. The learner UI suppresses dates for postponed/cancelled cycles and
  does not show countdowns. Define transition policy and scheduled activity
  behavior before adding either.
- [ ] Establish a manual source-check cadence and change-review procedure for
  the official TNPSC/NTA sources. Do not bypass blocked pages or publish
  unreviewed extraction results.
- [ ] Expand the partial syllabus and question mappings through verified
  source review. Display syllabus version, denominator, mapped-question
  availability, and as-of date; do not imply that one answer masters a topic.
- [ ] Verify overlapping exam feeds deduplicate the same logical question and
  share the learner's valid first attempt without double-counting engagement
  or progress.
- [x] Add creator follows and pseudonymous public profiles; creator-authored
  quiz posts now join topic-mapped questions in the Following feed. API tests
  cover follow/unfollow, profile privacy, block denial, and topic/creator feed
  union without duplicate quiz entries.
- [x] Add stable public quiz URLs, answer-safe previews/Open Graph metadata,
  share/copy actions, and a practice link to the exact quiz. Private drafts are
  unavailable; the route uses no external redirects.
- [~] Exam discovery supports authority/name search, country code, cycle status,
  and followed cycles. Add subject/region filters and improve discovery across
  followed topics and attempt state; retain accessible loading, error, and
  empty states.
- [ ] Grow the question collection toward the blueprint's *proposed* 300–500
  reviewed questions across 2–3 focused tracks and general practice, with
  about 30 per selected topic where feasible. Treat this as a reviewed-content
  target, not permission to copy protected exam banks.

**Exit evidence:** follow/unfollow multiple exam cycles; exam and topic feed
filters work after reload; no duplicate logical question or double first
attempt; version changes preserve prior history; tentative/unknown dates never
show a misleading countdown; approved notice and source/reviewer requirements
are enforced; source-check cadence and lifecycle transition policy are
documented.

### M3 — Editorial workflow and social safety `[~]`

**Already in place:** learner comment/report/block controls, guideline
acceptance, soft deletion/edit history, report snapshots, block-aware feed and
interaction checks, report-resolution API, and creator draft/review screens.

- [~] Build a role-protected moderator console to review reports, preserve
  evidence, view snapshots/history, assign outcomes, remove content, record
  reasons, and audit moderator actions. The report queue can review/resolve
  reports and remove comments with a reason; assignment, audit history, broader
  actions, and non-moderator failure evidence remain.
- [~] Comment creation and edits are each capped at 10 per 10 minutes, and
  new reports at 10 per hour, per account. Limits are serialized via the
  database and return a user-visible 429 and `Retry-After`; report, keyed
  comment creation, and unchanged-current-text edit retries avoid another
  quota charge. Migrate legacy clients to mandatory revision checks; add
  controls for other writes, coordinated multi-account abuse defenses,
  monitoring, and policy review.
- [x] Add a first editorial slice: private single-choice drafts, creator
  submission with rights attestation/source details, moderator approval or
  reasoned rejection, immutable approved versions, and separately versioned
  revisions after rejection.
- [x] Allow social-topic selection and explicitly reviewed exam-topic proposals
  in creator drafts. API tests cover private drafts, rejected revisions,
  explicit approval subsets, stale syllabuses, and public feed visibility.
- [ ] Extend the editorial studio with additional question templates,
  scheduling, published corrections, withdrawal, complete change history, and
  staged CSV/JSON imports. Approval and rejection are currently the only
  publication decisions; approval publishes immediately.
- [ ] Add staged CSV/JSON imports with dry-run validation, row-level errors,
  duplicate candidates, file/profile idempotency, rights/source fields, and
  no direct publication from import.
- [ ] Add machine validation for structure, answer keys, duplicates, unsafe
  content, and source URLs; machine checks flag issues but never certify
  factual correctness.
- [ ] Require human review of question correctness, explanation, source,
  rights, translation, and syllabus mapping before publication. Require
  additional review for disputed/high-risk content.
- [ ] Implement answer-key/question correction and withdrawal workflow:
  preserve historical attempts, create a new version, recalculate affected
  aggregates when justified, and notify affected learners where appropriate.
- [ ] Implement learner account export and deletion with documented retention,
  identifier/goal deletion, session revocation, and justified audit retention.
- [ ] Define report escalation, appeals, support contacts, staffing, and
  response targets before any public social launch. The API alone is not a
  moderation operation.
- [ ] Verify report/block/delete behavior in exam feeds and all notification
  channels once those channels exist.

### M4 — Release readiness `[ ]`

- [ ] Deploy the intended architecture to a non-production staging
  environment: Next.js web and FastAPI API on separate Cloud Run services,
  Cloud SQL PostgreSQL, and Firebase Authentication. Keep local development
  reproducible and isolated.
- [ ] Set region, monthly spend envelope, billing alerts, instance/concurrency
  caps, database pool limits, quotas, emergency pause switches, and owner
  access before provisioning paid resources.
- [ ] Configure separate least-privilege identities, Secret Manager,
  deployment identity/workload federation, secure environment configuration,
  and credential scanning. No service-account keys or secrets in app bundles,
  logs, or Git.
- [ ] Configure recurring encrypted database backups/PITR, retention, and a
  documented restore runbook. Rehearse restore into a separate database;
  verify attempts, syllabus history, and any scheduled/outbox state. Migration
  rehearsal backups do not substitute for ongoing backups.
- [ ] Define measurable API/web latency, error, availability, and database
  connection targets. Load-test an initial 50 concurrent API users, measure
  p95, and resolve bottlenecks before making scale claims.
- [ ] Add operational dashboards/alerts for errors, latency, stale source
  checks, moderation queue age, failed jobs, SQL connections, and spend.
- [ ] Complete security/privacy review, dependency scanning, threat review,
  incident response, and any remediation of critical/high findings.
- [ ] Complete accessibility verification: keyboard focus, screen-reader
  labels, text scaling, contrast/dark mode, non-colour status, touch target
  size (48 dp on Android), and offline/retry behavior.
- [ ] Complete privacy, terms, consent, target-age, child-safety, content
  rights/takedown, and support-policy review for the actual audience and
  distribution channels. Age gating alone is not a compliance determination.
- [ ] Build a functional Android client against the shared API: Firebase
  sign-in/out, feed, quiz answer/result restore, follows, likes, saves,
  discussions, accessible navigation, and reliable offline/error states.
- [ ] Define and test iOS support/distribution after the Android-first P0
  client path is stable; reuse the shared API and account, but verify platform
  authentication, navigation, accessibility, and release requirements
  independently.
- [ ] Produce a signed Android AAB and run internal/closed testing on real
  devices. Verify store listing, data-safety declarations, reviewer access,
  target API, package/account status, and current Play policies before release.

### M5 — Pilot and public launch `[ ]`

- [ ] Run a limited adult-focused cohort only after M4 safety, privacy,
  moderation, backup, security, and support gates are met.
- [ ] Publish only reviewed, rights-cleared content and source-checked exam
  notices. Keep independent-preparation disclaimers and official links clear.
- [ ] Ship useful, indexable web exam/topic pages and safe public quiz links;
  keep private pages, drafts, thin duplicates, and answer keys out of search
  previews.
- [ ] Instrument consented, privacy-minimized activation, D7 retention,
  coverage denominator, topic accuracy, moderation load, support response,
  and service cost. Define each metric before collecting it.
- [ ] Review real cohort evidence, content supply, retention, moderation
  capacity, cost, and store status before expanding the pilot.
- [ ] Obtain explicit owner go/no-go for production spend and public release.

### M6 — Optional P1/P2 extensions `[~]`

These are not required for the initial P0 product and remain disabled until
their review and operational gates pass.

- [~] Timed mock preview: moderator-authored immutable private question
  snapshots, configurable duration and scoring, server-owned deadline,
  resume, persisted/flagged answers, atomic idempotent submission, negative
  marking, and per-attempt release after submission or expiry. Expired
  attempts are finalized on next access. Mock attempts do not alter
  individual quiz first attempts. API routes are disabled by default behind
  `TIMED_MOCKS_ENABLED`; no mock is published automatically.
  Complete independent editorial review, withdrawal/correction, operational
  and abuse controls, mobile UX, and release readiness. This is not a
  proctored exam: users may submit early and share released answers. There is
  no leaderboard or claim of question secrecy after individual release.
- [ ] Allowlisted notice monitoring that stages source changes for human
  review; never auto-publish parsed notice facts.
- [ ] AI-assisted drafting behind feature flags, strict quotas/cost controls,
  versioned prompts, no user PII in prompts, source checks, and mandatory
  human approval; never auto-publish.
- [ ] Ads, subscriptions, paid packs, and billing only after consent, ad
  labeling/frequency, entitlement, purchase validation, refund, renewal,
  restore, quota, and cost tests pass and the owner approves.
- [ ] Adaptive ranking, streaks/XP, revision queues, and other retention
  features only with explicit metrics, privacy/safety review, and no
  manipulative exam-anxiety patterns.
- [ ] Educator groups or licensed courses only after separate privacy,
  licensing, payout, support, and institutional-contract review.

## Blueprint acceptance-test traceability

The blueprint requires all A01–A13 and E01–E10 evidence, not just a successful
web build. Status here is conservative: a feature existing does not prove
every scenario has passed on every target platform.

| Test | Current status | Required evidence / remaining work |
|---|---|---|
| A01 Authentication | `[~]` | Valid Firebase sign-in and protected API paths exist. Add/retain explicit expired-token, wrong-project, guest-denied, web, and mobile tests. |
| A02 Answer privacy | `[~]` | API DTOs omit answer keys before attempt and comments are spoiler-gated. Inspect API, HTML, metadata, caching, and share previews for leaks. |
| A03 Grading and restore | `[~]` | Server grading, first-attempt persistence, reload restore, explanations, and filters exist. Verify correct/wrong fixtures and a second device/session. |
| A04 Idempotency | `[~]` | Idempotent first-attempt handling and focused regression tests exist. Reconfirm concurrent PostgreSQL duplicates, network retry, changed payload conflict, and no duplicate counters/XP. |
| A05 Likes/saves/follows/blocks | `[~]` | Likes, bookmarks, topic, exam, and creator follows, plus blocks exist. Verify repeat/undo counts and every prohibited blocked interaction. |
| A06 Comments | `[~]` | Attempt gate, replies, reports, edits/deletes, blocking, keyed creation retries, and opt-in edit revisions exist. Migrate legacy clients and verify stable pagination, hidden/deleted body privacy, reports, and cross-exam behavior. |
| A07 Creator review | `[~]` | Private single-choice drafts, topic selection, reviewed exam proposals, source/rights attestation, approval/rejection, and immutable approved versions exist. Add scheduling, published corrections/withdrawal, broader templates/imports, and full editorial history. |
| A08 Dashboard | `[~]` | Basic first-attempt counts/accuracy exist. Add fixture-verified streak/XP/timezone/zero-attempt semantics; revision behavior remains deferred. |
| A09 Sharing | `[~]` | Stable web share URLs, answer-safe Open Graph metadata, exact-quiz practice links, and private-draft hiding exist. Add native app/deep links and crawler-level preview verification. |
| A10 Safety/deletion | `[~]` | Report/block, moderator API, and initial report-review UI exist. Add audit history, authorization evidence, export/deletion, revocation, retention, and completion evidence. |
| A11 Accessibility | `[ ]` | Test keyboard, screen reader, labels, 48 dp Android targets, scaling, dark mode, non-colour states, and offline recovery on web and mobile. |
| A12 Release operations | `[ ]` | Staging load/security tests, restore rehearsal, secret/dependency scans, and signed Android AAB/device tests remain. |
| A13 Monetization | `Deferred` | No ads/billing enabled. If enabled later, pass consent, labeling/frequency, purchase/refund/renewal/restore, and quota/cost tests first. |
| E01 Overlapping exam goals | `[~]` | Test multiple follows, filtered feed, logical-question dedupe, and concurrent overlapping submissions without duplicate first attempts or XP. |
| E02 Syllabus version | `[~]` | Versioned partial syllabuses exist. Test a new version preserves attempts and visibly updates the coverage denominator. |
| E03 Date/campaign change | `[~]` | Date certainty exists. Test tentative/unknown no-countdown and postponed-cycle schedule cancellation once scheduling exists. |
| E04 Source/reviewer gate | `[~]` | Reviewed cycle/source constraints exist. Add notice history and prove unapproved sources/notices are invisible. |
| E05 Import | `[ ]` | Validate invalid rows, dry-run errors, duplicates, and repeat-import idempotency. |
| E06 Scheduling | `[ ]` | Test retry, worker crash, and exactly-once visible publication under at-least-once dispatch. |
| E07 Corrections | `[~]` | Question versions and attempt history exist. Build corrected-key workflow and prove stats/XP treatment preserves audit history. |
| E08 Safety in exam context | `[~]` | Report/block exist. Add deletion and notification integration, then test in exam feeds and notice paths. |
| E09 Timed mocks | `[~]` | Disabled-by-default preview includes deadline/resume, duplicate submit, negative marking and per-attempt release. Independent review, withdrawal, mobile and operational gates remain. |
| E10 Entitlements/cost | `Deferred` | No paid features enabled. Test purchase/refund/quota/cost controls before any paid feature launch. |

## Product decisions and explicit non-goals

- The initial exam pilot is UGC NET English/Paper I, TNPSC Group IV, and
  general aptitude practice. General aptitude is not represented as an
  official exam.
- Revision attempts are deferred; first-attempt history remains authoritative.
- The product is one social quiz platform with exam mode as a feed filter, not
  separate near-identical apps per exam.
- Do not add direct messages, live proctoring, cash prizes, exam registration,
  government-application flows, or “guaranteed pass” claims.
- Do not copy copyrighted question banks, exam papers, or explanations without
  verified rights. Do not fabricate dates, source checks, reviewers, or
  editorial approval.
- Paid cloud provisioning and public release remain gated on owner approval,
  budget, policy review, content readiness, and operational capability.

## Update procedure

When completing a task, update its checkbox and acceptance-test row in the same
change. Include the migration/API/UI/test evidence or reason for deferral. Keep
this roadmap consistent with `README.md` and update its snapshot date when the
roadmap itself materially changes.
