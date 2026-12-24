# Learning Resource Hub

A learning resource sharing platform with personalized recommendations, built as a
final-year project for Infolink University College (initial campus: Hawassa).

**Status:** Increments 1-3 complete (accounts, roles, academic structure, profiles, document upload, validation, malware-scan hook, moderation, YouTube video tutorials, sorting, download history).
See `docs/ROADMAP.md` for what comes next.

## Stack
Django 5.2 · Bootstrap 5 · PostgreSQL (production) / SQLite (local) · WhiteNoise · Render.
Uploads are stored in a private folder (`private_media/`) for now; private S3-compatible storage (Cloudflare R2) is added at deployment.

## Quick start (local)
```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # optional for local dev
python manage.py migrate
python manage.py seed_sample_data                     # optional, clearly labelled [SAMPLE] data
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000/ . No cloud account is needed locally.

## Uploads and moderation
1. A verified student or lecturer uploads a file (PDF, DOC, DOCX, PPT, PPTX, TXT, default max 20 MB).
2. The server checks the real file contents, not just the name, then stores it under a random name in `private_media/`.
3. It is scanned with ClamAV if configured. **If no scanner answers, the file is never marked clean.**
4. A moderator (role set by an admin) opens **Review**, checks the file, and approves or rejects with a reason.
5. Only approved files appear in Browse. All downloads go through Django, which checks permissions.

To try it locally: verify a student in `/admin/`, create a second user and set its **Role** to *Moderator*
(and tick Verified), then log in as each. In development mode a moderator may approve a file the scanner
could not check; in production this is off.

Optional ClamAV (Fedora): `sudo dnf install clamd clamav-update`, then set
`RESOURCE_SCANNER=apps.resources.scanning.ClamAVScanner` and `CLAMAV_HOST=127.0.0.1` (or `CLAMAV_UNIX_SOCKET`) in `.env`.

## Videos
Verified students and lecturers can share a **YouTube link** (Upload page, "YouTube video" tab). Nothing is copied:
the app stores only the video id, plays it with YouTube's privacy-enhanced embed, and links to the original.
The title is filled from YouTube when possible (you can edit it). Videos go through the same moderation queue; the
moderator watches the embedded video before approving. Set `VIDEO_FETCH_TITLES=false` to stop the server contacting YouTube.

## Tests
```bash
python manage.py test apps
```

## Configuration
All via environment variables (see `.env.example`): secret key, allowed hosts, `DATABASE_URL`,
platform name, institution name and brand colour. Institution branding is configuration, not code.
`manage.py` uses `config.settings.dev`; WSGI/ASGI use `config.settings.prod`.

## Roles
- **Student**: self-registers. Cannot upload until an admin verifies the account.
- **Lecturer**: self-registers as a *request*; an admin verifies it. No admin rights.
- **Moderator / Admin**: only an administrator can assign these (Django admin). Public
  registration cannot create them (covered by tests).

Verify users in Django admin: Users -> select -> "Verify selected users".

## Who can do what
- Visitor: register, log in.
- Student: browse, search, download, save, rate, recommendations. Can request upload access.
- Class representative (verified student): also uploads to their own department's courses.
- Lecturer (verified): uploads to their department's courses.
- Moderator: reviews uploads and verifies people for ONE department (or all, if no department is set).
- Administrator: everything, including roles, deactivation and the academic structure.
Staff use **Manage users** (top menu, "Users") to verify lecturers and approve class representative requests.

## Look and theme
`static/css/app.css` starts with colour tokens for the light and dark palettes (the two dark blocks must stay identical; a test checks this). The header button cycles Auto, Light and Dark. The animated book, the shelf and the sign-in book wall are CSS only (templates `core/_book.html`, `core/_shelf_spines.html`, `accounts/_wall.html`).

## Reports, analytics and limits
- Any signed-in user can use **Report a problem** on approved material; moderators handle it under **Review -> Reports**.
- **Analytics** (staff menu) shows usage and moderation numbers, scoped to the moderator's department.
- Public forms are rate limited (`RATE_LIMITS` in settings). Behind a proxy set `TRUSTED_PROXY_COUNT`. Set `CONTACT_EMAIL`.
- Privacy and acceptable-use pages live at `/privacy/` and `/acceptable-use/` (drafts for Infolink to review).
- Check a deployment with `DJANGO_SETTINGS_MODULE=config.settings.prod python manage.py check --deploy`.

## Daily job
`python manage.py expire_class_reps` ends class representative access that has run out and sends reminders. Run it once a day (a cron job on Render).

## Deployment (Render)
1. Push to GitHub, create a Render Blueprint from `render.yaml` (web service + PostgreSQL).
2. Set `DJANGO_ALLOWED_HOSTS` (your `onrender.com` host) and `CSRF_TRUSTED_ORIGINS` (`https://...`).
3. Health check path: `/health/`.
4. Create the first admin with `python manage.py createsuperuser` in the Render shell.
5. Enable automated database backups on your Render Postgres plan and test a restore before the demo.

## Project layout
```
config/     settings (base/dev/prod), urls, wsgi
apps/
  core/       landing, dashboard, health check, branding
  accounts/   custom User (roles), profiles, auth views, login throttle
  academics/  campus, department, program, course, semester, enrollment
  resources/  upload, validation, scanning, private storage, browse, download
  moderation/ review queue, approve/reject/hide, rules
  accounts/   (also: Manage users pages, upload-access requests, user_admin.py rules)
  interactions/    bookmarks, ratings, reviews (and moderator hiding)
  notifications/   in-platform notifications, admin announcements
  recommendations/ scoring engine, impression/click tracking (shown on the Home page)
docs/       architecture, assumptions, roadmap
```

## Deployment
See `docs/DEPLOY.md` (Render + PostgreSQL + Cloudflare R2). Local development keeps using SQLite and a local private folder; production is switched by environment variables (`PRIVATE_STORAGE=s3`, `DATABASE_URL`, ...).
