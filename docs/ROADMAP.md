# Roadmap (iterative and incremental)

| # | Scope | Status |
|---|-------|--------|
| 1 | Foundation, settings split, custom user + roles, academic models, registration/login/profile, course selection, tests | **Done** |
| 2 | Document upload + validation (extension, signature, size), private storage, ClamAV hook, moderation queue | **Done** |
| 3 | Video links (YouTube), video discovery page, sorting (newest/popular), kind and department filters, download history | **Done** |
| 4 | Content-based recommendations (configurable weights), bookmarks, ratings, reviews, notifications, highest-rated sort | Next |
| 5 | Admin dashboard and analytics, reports, audit log, security hardening | |
| 6 | Full test pass on PostgreSQL, deployment, report chapters, demo | |

Each increment must end with working, tested functionality before the next begins.
Scoping advice: if time runs short, drop reviews and the analytics charts first; keep moderation,
search, and recommendations.
