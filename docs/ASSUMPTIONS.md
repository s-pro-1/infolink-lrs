# Assumptions and open questions

Nothing here is verified Infolink policy. Items marked **ASK** need a real answer from the institution.

## Decisions made
- Single `User` model with a `role` field (student, lecturer, moderator, admin) plus an `is_verified`
  flag. Simpler to explain and test than separate user tables.
- Public registration can only create students and lecturer *requests*. Privileged roles are
  assigned by administrators only.
- Login throttling uses Django's cache (per-IP, 5 failures / 5 minutes). The default in-memory cache
  is per-process; use a shared cache (e.g. Redis) if you run several workers.
- Academic data is entered through the admin interface. `seed_sample_data` creates placeholder rows
  labelled `[SAMPLE]` and is for development only.
- Hawassa is created as the only campus in the sample data; the schema supports more campuses.
- Dev uses SQLite for zero-setup; production requires PostgreSQL via `DATABASE_URL`.
  **Run the tests against PostgreSQL before the final demo.**
- Bootstrap loads from a CDN in this increment. For low-bandwidth use, vendor it locally later.

## Open questions (ASK)
- How do students and lecturers get verified (student ID list? department head approval?).
- Real list of departments, programs, courses, levels and semester naming (Ethiopian vs Gregorian calendar).
- Official branding, logo and colours (kept configurable until provided).
- Does the university have rules on sharing past exams and lecturer materials?
- Is a university email domain available for automatic verification?
- Who will moderate after the project is handed over?

## Increment 2 decisions
- Files are stored on local disk in `private_media/` (outside the web root and MEDIA_URL) during development.
  At deployment, replace `get_private_storage()` in `apps/resources/storage.py` with a private S3/R2 bucket.
  Note: Render's disk is not persistent on the free tier, so cloud storage is required for production.
- Documents and videos will share the `Resource` model; videos (Increment 3) reuse the same moderation flow.
- Upload checks look at real file bytes (signature, Office package structure, macro/program entries, size).
- Legacy `.doc`/`.ppt` are accepted but can carry macros; they rely on ClamAV and the moderator. Consider
  dropping them if the institution does not need them.
- Antivirus does not detect inappropriate content. Every file needs human approval (no auto-approval).
- Without a configured scanner, files stay "scanner unavailable" and can only be approved in development mode.
- Rejected infected files are deleted from storage; rejected clean files are kept so the uploader can see the reason.
- Per-user upload limit: 20 per hour (configurable). Download counts exclude the uploader's own downloads.
- Not built yet (later increments): notification to the uploader on approve/reject (Increment 4), reporting
  resources (Increment 5), in-browser PDF preview (future).

## Increment 3 decisions
- Videos are YouTube only. We store the 11-character video id and rebuild every URL from it; links to other sites,
  look-alike domains, playlists and channels are refused.
- Playback uses the youtube-nocookie.com embed (privacy-enhanced mode). Thumbnails load from i.ytimg.com, so YouTube's
  servers see the viewer's IP address when a video list is shown. Remove thumbnails if that is unacceptable.
- The title is fetched server-side from YouTube's public oEmbed endpoint and fails soft (offline, private video, timeout).
  Set VIDEO_FETCH_TITLES=false to disable.
- Videos have no file, so there is no virus scan; the moderator must watch the video before approving.
- The same video cannot be active (pending, approved or hidden) twice for one course; it can be re-shared after a rejection.
- "Most popular" sorts by downloads plus views. A video view is counted once per browser session and not for the uploader.
- No automatic check that a video still exists on YouTube later. Moderators can hide a broken one.
- Semester filter is not built: courses are not linked to a semester in the data model yet.
- "Highest rated" sorting arrives with ratings in Increment 4.
- Download history shows the user's 50 latest downloads; items that were hidden or rejected later show as unavailable.

## Increment 4 assumptions
- Recommendations are content-based (profile + behaviour + popularity + recency + rating quality). Collaborative filtering and machine learning are deliberately not used: a single college has too little interaction data at the start, and every recommendation must be explainable.
- All scoring weights are settings (RECOMMENDATION_WEIGHTS); the values are starting points, not tuned on real data.
- Ratings use a Bayesian average (prior mean 3.0, weight 3) so one 5-star vote does not outrank many good votes.
- Only verified students and lecturers may rate; uploaders cannot rate their own work; moderators review, they do not rate.
- Reviews show first name or username only. A hidden review stays hidden even if its author edits it.
- Impressions, clicks and views are kept 180 days (INTERACTION_RETENTION_DAYS); purge with `python manage.py purge_interactions`.
- Notifications are in-platform only (no email). Announcements are sent from the Django admin.

## Increment 4.5 assumptions (roles)
- Only verified lecturers and verified class representatives can upload, and only to their own department's courses.
- A class representative is a student whose request was approved by an administrator or by the moderator of that student's department. A student's department is whatever they chose in their profile, so the moderator must check the student ID before approving.
- A moderator with no department set is a global moderator (all departments). Only an administrator can assign roles or a moderator's department. Administrators are created only with `createsuperuser`.
- REQUIRE_STUDENT_APPROVAL (default off): when on, students must be verified before they can read material. Infolink's real policy is unknown.
- Student ID and section are collected on the upload-access request; no ID photos are stored.

## Increment 4.6 assumptions (class representative lifecycle)
- Class representative access lasts 365 days by default (CLASS_REP_VALID_DAYS) and is renewable by request in the last 30 days or after it ends. Infolink's real academic-year dates are unknown, so a fixed number of days is used instead of a calendar rule.
- At most 2 active representatives per department section (CLASS_REP_MAX_PER_SECTION). A section is the text entered in the request (e.g. "Year 3 Section 1"), compared without regard to capitals; consistent spelling matters, so moderators should check it.
- The `expire_class_reps` command should run once a day (a Render cron job at deployment; run it by hand while developing). Access also stops on its own on the end date, because the upload rule checks the date.
- Who appoints a class representative at Infolink is unknown; the system assumes the department moderator decides after checking the student's ID and section.

## Increment 5 assumptions (reports, analytics, hardening, policies)
- The privacy notice and acceptable-use rules are DRAFTS that describe what the software does. Infolink must review them (and its own rules win). Set `CONTACT_EMAIL` to a real mailbox.
- Reports are only for approved material. Hiding material through a report closes the other open reports about it. A person may file at most 10 reports a day (REPORTS_PER_DAY). The uploader is not told who reported.
- Analytics show counts and titles only, never names. A department moderator sees only their own department; administrators see everything, including people counts. Click rate is a usefulness signal, not proof of recommendation quality.
- Rate limits (sign-up 10/hour, password reset 5/hour, admin login 10/5 min, per visitor address) are kept in each server process's memory. With several gunicorn workers the real limit is higher; use Redis or the database cache for stronger limits. TRUSTED_PROXY_COUNT must match the proxies in front of the app (Render = 1), otherwise everyone looks like one address.
- `check --deploy` is clean except SECURE_HSTS_PRELOAD, left off on purpose: preloading is hard to undo and needs the final domain.
- No Content-Security-Policy yet: pages use inline scripts and styles and CDN assets. Listed as a limitation.
- Existing accounts created before this increment have no recorded acceptance date.
- Account self-deletion is not built; the privacy notice says to ask an administrator.

## Increment 5.5 assumptions (look and feel)
- Dark mode follows the device setting until the person presses the Theme button (Auto -> Light -> Dark). The choice is kept in that browser only (localStorage); it is not stored on the server and does not follow the person to another device.
- Animation is decoration only (see Increment 5.6 below), plus short page, card and button transitions. Everything stops when the device asks for reduced motion.
- Bootstrap, Google Fonts and the theme script still load from the internet; the Bootstrap dark theme is switched with `data-bs-theme`.
- Contrast of the main text/background pairs was checked by calculation (at least 4.5:1) in both themes. No formal accessibility audit or screen-reader test was done.
- Colours are defined as roles (--bar, --btn, --link, --warn-bg ...) in one place in `static/css/app.css`; a different institution colour set means changing those tokens.
- After a CSS update, browsers may keep an old stylesheet; the stylesheet link carries a version (`ASSET_VERSION`, from the file's modification time) to prevent that. In production, hashed file names do the same job.

## Increment 5.6 assumptions (landing and sign-in art)
- The book, the shelf and the wall are pure CSS drawings: no images, no animation library, hidden from screen readers (aria-hidden). The page text on the book ("Past exams", "Joins", ...) is invented decoration, not real course content. The spine labels are generic subject words, not Infolink's course list.
- The book uses 3D transforms; very old browsers show it flat. When the device asks for reduced motion, nothing moves.
- The shelf is repeated eight times in the page so it loops smoothly on wide screens; this adds some page weight (decorative markup only).
- The old floating bubbles were removed.

## Increment 5.7 assumptions (Home and menu)
- The student dashboard is the Home page and holds the recommendations. The separate "For you" page was removed; `/for-you/` redirects to Home so old links and bookmarks still work. The scoring engine is unchanged.
- Order on Home: picks with a short reason, new material in the student's courses (items already shown as picks are not repeated), videos, then the side column (courses, share material, activity, and the profile checklist, which disappears once the three steps are done).
- A student waiting for approval sees no materials on Home (same rule as Browse).
- Lecturers and staff see their quick actions plus "Recently added"; picks are personalised for students only.
- Videos are no longer a separate menu item; they are found with the "Videos only" filter in Browse (the old Video tutorials page still works at its address).
- Staff tools (Users, Review queue, Reports, Analytics) sit under one "Manage" menu with waiting counts. The counts are computed only on pages a moderator opens, with one small query each; this is not load-tested.

## Increment 6 assumptions (deployment preparation)
- The full test suite (now including new tests) was run against a real PostgreSQL 16 server in the build environment and passes; this found one test helper that broke on PostgreSQL (fixed). The application code needed no change for PostgreSQL. Performance on PostgreSQL was not measured.
- Cloud storage: `PRIVATE_STORAGE=s3` stores uploaded files in a private S3-compatible bucket (written for Cloudflare R2). It was verified against a SIMULATED S3 server (moto), including upload, download through the Django view, no-overwrite and "no public URL". It has NOT been run against the real Cloudflare R2 service.
- The scanner client was checked against a fake clamd that speaks the real INSTREAM protocol over a TCP socket. A real ClamAV daemon has NOT been tried; a real EICAR test is step 5 of docs/DEPLOY.md.
- In production, uploaded files can be approved only after a clean scan (fail closed). Running ClamAV needs a paid server with about 2 GB of memory. For a short supervised demo, `ALLOW_APPROVE_WITHOUT_SCAN=true` can be set; files are then not virus-checked, which must be stated in the report.
- Rate limits and login throttling use a database cache in production so all server workers share the counters (the cache table is created at each deploy). The database cache is not strictly atomic, so under heavy parallel abuse a few extra requests can slip through; Redis would be stronger (`REDIS_URL`).
- Without a mail server, password-reset e-mails are printed to the server log, not delivered.
- Render's free database expires after 30 days and the free web service sleeps when idle; this is acceptable for a demonstration only.
- The first administrator is created from environment variables by `ensure_admin` (no terminal is needed). The password variable must be removed after the first deploy.
- Nothing has yet been deployed to the real Render or Cloudflare services.

## Increment 5.8 assumptions (menu restored, library look)
- The owner did not like the Increment 5.7 menu (Manage dropdown, bell, no Videos item), so the 5.6-style text menu was restored. The merged Home page (recommendations on the dashboard, `/for-you/` redirecting to it) was kept. Waiting counts now appear on the Users, Review and Reports links.
- The library look (shelf band on Home, plank under page titles, spine-coloured card edges, bookmark ribbons) is CSS only and decorative; it was checked in Chromium at 375/768/1280/1366 px in light and dark. It has not been tested with real users, and the owner's preference is one person's opinion, not research.

## Increment 5.9 assumptions (parts adopted from a second front-end design)
- A second front-end design (made by another AI from the same written brief) was compared with this one. Only five parts were adopted, at the owner's request: the cream paper palette, the avatar in the account menu, the bookmark-icon Save button, the course-book spines on Home, and the footer. Its navigation menu, small capital-letter labels above headings and the highlighter bar under the recommendation reason were NOT adopted.
- On Home, a student who has picked courses sees those courses as spines on the plank (decorative, hidden from screen readers; the same courses are listed as text under My courses). A student with no courses, and every other role, still sees the drifting shelf.
- Colours were changed only through the colour tokens; the light and dark text colours were re-checked against their backgrounds (all at least 4.5:1: ordinary text, muted text, links and warning text).
- Checked in Chromium at 375/768/1280/1366 px in light and dark (no sideways scrolling, header still 56 px). Not tested with real users or on real phones.

## Increment 5.10 assumptions (optional e-mail, username = student ID)
- E-mail is optional. An account without e-mail cannot use "forgot password" by e-mail; an administrator sets a new password in `/admin/`. The sign-up and reset pages say so. A person who gives an e-mail still cannot share it with another account (checked ignoring capitals, by the form and by a database rule); any number of accounts may have none.
- The username is the sign-in name. The sign-up page suggests the student ID. Django usernames cannot contain a slash, so if Infolink's IDs contain slashes the person must write a dash instead; the real ID format is unknown. The system does not check that a username really is a student ID (the real student ID is asked for separately in the upload-access request and checked by a moderator).
- Privacy note: the uploader and reviewers are shown by full name, falling back to username only if no name exists; names are required at sign-up, so student IDs used as usernames are normally not shown to other students. This was not re-audited page by page.
- The administrator created by `ensure_admin` no longer needs `DJANGO_SUPERUSER_EMAIL`.
