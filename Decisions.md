# Decisions

Major design choices, newest first, with what was rejected and why.

## 2026-12-23: Topic + role instead of AI title matching
**Chosen:** accept unlisted titles that contain a topic and a role, if the ad also names enough matching skills.
**Why:** it catches titles such as "Decisioning Analyst" and "Associate - Data & AI", and you can see and edit why.
**Rejected:** *an AI embedding model:* a very large download on every cloud run, and hard to explain when it is wrong. Worth another look if good titles are still missed.

## 2026-12-23: Keep a job when the wording is unclear
**Chosen:** deal-breakers only fire on clear requirements. "PhD preferred" and "Master's or PhD" are kept.
**Why:** a wrongly kept job costs a glance; a wrongly dropped one is never seen.

## 2026-12-23: Senior titles are blocked by one rule
**Chosen:** `exclude_senior_titles`, on top of the listed phrases.
**Why:** a list of exact phrases misses "Sr. Business Analyst" or "Senior Technical Product Manager". "Chief of Staff" and "Lead Generation" are not treated as senior.

## 2026-12-23: One row per job, even when it fits two profiles
**Chosen:** the best-scoring profile is listed first under "Fits".
**Rejected:** *a separate history per profile:* the same job would appear twice.

## Earlier: free and offline scoring
**Chosen:** fixed scoring rules. **Rejected:** a paid AI scorer, removed in commit `0155f66`.
