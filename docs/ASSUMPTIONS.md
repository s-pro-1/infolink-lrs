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
