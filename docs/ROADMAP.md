# Roadmap (iterative and incremental)

| # | Scope | Status |
|---|-------|--------|
| 1 | Foundation, settings split, custom user + roles, academic models, registration/login/profile, course selection, tests | **Done** |
| 2 | Document upload + validation (extension, signature, size), private storage, ClamAV hook, moderation queue | **Done** |
| 3 | Video links (YouTube), video discovery page, sorting (newest/popular), kind and department filters, download history | **Done** |
| 4 | Content-based recommendations (configurable weights), bookmarks, ratings, reviews, notifications, highest-rated sort | **Done** |
| 4.5 | Roles and user management: class representatives, department moderators, Manage users pages, upload-access requests, optional student approval, header/mobile fixes | **Done** |
| 4.6 | Class representative lifecycle: expiry and renewal, per-section limit, one-step replacement, daily expire job | **Done** |
| 5 | Resource reporting, staff analytics page, security hardening (rate limits, headers, deploy check), privacy and acceptable-use pages with sign-up acceptance | **Done** |
| 5.5 | Visual redesign: dark mode (follows device, Auto/Light/Dark button), colour tokens, gentle motion | **Done** |
| 5.6 | Landing and sign-in art: animated page-turning book, drifting bookshelf, scrolling book wall on sign-in/sign-up (replaces the bubbles) | **Done** |
| 5.7 | Dashboard becomes Home with the recommendations (picks with reasons, new in your courses, videos); `/for-you/` redirects to Home; shorter menu (Home, Browse, bell, Manage for staff, account); Videos folded into Browse | **Done** |
| 5.8 | After owner feedback: 5.6 text menu restored (Dashboard, Browse, Videos, Upload, Notifications, Users, Review; Reports and Analytics in the account menu); Home keeps the merged recommendations; library look inside the site (reading-room band with a small shelf on Home, shelf plank under page titles, book-spine cards, bookmark ribbons) | **Done** |
| 5.9 | After comparing with a second front-end design: warm cream "paper" colours (light and dark), round avatar with the first letter in the account menu, bookmark-icon pill Save button, the student's own courses drawn as book spines on the Home shelf, dark-green footer with a yellow top line. The 5.6 menu was kept. Front end only (CSS and templates) | **Done** |
| 5.10 | After owner request: e-mail is optional at sign-up and in the profile (only needed to reset a password by e-mail); the sign-up username is described as the student ID (or any username); one migration | **Done** |
| 6 | PostgreSQL test pass, cloud storage (R2), shared rate-limit cache, deployment blueprint and guide, first-admin command | **Code done; actual deployment pending** |
| 7 | Deploy for real, real ClamAV test, final docs, demo | |

Each increment must end with working, tested functionality before the next begins.
Scoping advice: if time runs short, drop reviews and the analytics charts first; keep moderation,
search, and recommendations.
