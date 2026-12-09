# ADR 0001: Canonical question identity

- Status: accepted
- Date: 2026-12-08

## Context

The product has social quiz posts as well as exam practice. A question may be
used by more than one quiz, topic, exam, syllabus version, or language. Copying
question text into each quiz would split attempts and make corrections
inconsistent. Approved question content and answer keys must also remain
protected from public responses.

## Decision

- Give each logical question a stable `questions.id`, independent of any quiz
  post or exam mapping.
- Store content in numbered `question_versions`. An approved version is
  immutable; corrections create a new version and retain links to past attempts.
- Store answer keys in a separate `question_answer_keys` relation. Public
  question responses must never serialize that relation.
- Represent later exam/syllabus mappings and quiz membership as relations to
  question versions, not as duplicated question payloads.

## Consequences

Attempts can refer to an exact question version while social posts and exam
tracks reuse the same logical question. Corrections can preserve historical
context. API DTOs and authorization checks must explicitly exclude answer keys;
this is an acceptance-test requirement, not merely a frontend convention.

The first migration establishes the identity/version/key boundary. Full
quiz-attempt, exam-cycle, syllabus, and moderation schemas will be introduced
in their corresponding milestones.

