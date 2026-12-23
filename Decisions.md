# Decisions

Major design choices, newest first, with what was rejected and why.

## 2026-12-23: Senior titles are blocked by one rule
**Chosen:** `exclude_senior_titles`, on top of the listed phrases.
**Why:** a list of exact phrases misses "Sr. Business Analyst" or "Senior Technical Product Manager". "Chief of Staff" and "Lead Generation" are not treated as senior.

## 2026-12-23: One row per job, even when it fits two profiles
**Chosen:** the best-scoring profile is listed first under "Fits".
**Rejected:** *a separate history per profile:* the same job would appear twice.

## Earlier: free and offline scoring
**Chosen:** fixed scoring rules. **Rejected:** a paid AI scorer, removed in commit `0155f66`.
