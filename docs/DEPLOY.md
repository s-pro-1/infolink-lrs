# Deploying the Learning Resource Hub (Render + Cloudflare R2)

This guide is written for a first deployment. Nothing here has been run against the real Render or
Cloudflare services yet (the build environment has no access to them); the code paths were tested
locally against PostgreSQL 16 and a simulated S3 bucket. Expect to fix small things on the first try,
and tell me what the dashboards show.

## What runs where
| Part | Where | Why |
|---|---|---|
| The Django web app | Render "web service" | runs `gunicorn`, serves pages and static files (WhiteNoise) |
| Database | Render PostgreSQL | all accounts, resources (records), reports... |
| Uploaded PDFs/Office files | Cloudflare R2 (private bucket) | Render's disk is wiped on every deploy |
| Virus scanner | a ClamAV daemon (optional, see step 5) | uploaded files are scanned before a moderator can approve them |

Files never get a public link. A student downloads through our Django page, which checks permissions and
streams the file from R2.

## Costs and limits you must know first
- Render free web services go to sleep after ~15 minutes without visits (first visit then takes about a minute).
- The free Render PostgreSQL database EXPIRES after 30 days. For a demo this is fine; for anything that should last, choose a paid database plan in `render.yaml` (or export your data before it expires).
- Cloudflare R2 has a free allowance (10 GB storage) but needs a payment card on the account.
- ClamAV needs about 1.5-2 GB of memory, which is a paid server on Render. See step 5 for the options.
- Render's free plan has no terminal ("Shell"). That is why the first administrator is created from environment variables.

## Step 1. Put the code on GitHub
Already done (private repo `s-pro-1/infolink-lrs`). Render needs permission to read it: in Render, choose "Connect GitHub" and allow only that repository.

## Step 2. Create the R2 bucket (private)
1. Cloudflare dashboard -> R2 -> "Create bucket". Name it e.g. `lrs-private`. Keep it **private** (do NOT enable "Public access" and do NOT add a custom domain).
2. R2 -> "Manage API tokens" -> "Create API token" with permission **Object Read & Write**, limited to that bucket. Copy the *Access Key ID* and *Secret Access Key* (shown only once).
3. Note the S3 endpoint shown for your account: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`.

You now have four values: `R2_BUCKET`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`.

## Step 3. Create the Render services from the blueprint
1. Render dashboard -> New -> **Blueprint** -> choose the repo. Render reads `render.yaml` and proposes the web service and the database.
2. It asks for every variable marked `sync: false`. Fill:
   - `DJANGO_ALLOWED_HOSTS`: leave empty at first (the `...onrender.com` name is allowed automatically); put your own domain here later.
   - `CSRF_TRUSTED_ORIGINS`: leave empty at first.
   - `CONTACT_EMAIL`: a real mailbox for privacy questions (shown on the privacy page). Ask Infolink which one to use.
   - `R2_*`: the four values from step 2.
   - `CLAMAV_HOST`: leave empty until step 5.
   - `EMAIL_*` and `DEFAULT_FROM_EMAIL`: leave empty at first (see step 6).
   - `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD` (and, if you want one, `DJANGO_SUPERUSER_EMAIL`): your administrator login. Use a long passphrase.
3. Press "Apply". The first build runs: install packages, collect static files, create tables, create the cache table, create the administrator.
4. When the build is green, open the `https://....onrender.com` address. Log in at `/accounts/login/` with the administrator username and password.
5. **Immediately remove `DJANGO_SUPERUSER_PASSWORD`** from the service's Environment page (and save). The account stays; the command never changes an existing account.

## Step 4. Enter the real structure
Open `/admin/` and create: Campus -> Department -> Program -> Courses (and Years/Semesters if wanted). Create a moderator for each department (role "moderator", set the department). Do NOT run the sample-data command in production.

## Step 5. Virus scanning (decide this on purpose)
Production refuses to approve an uploaded file unless it was scanned clean. Video links are not affected. You have three options:
- **A. Real scanner (recommended for real use).** Run ClamAV in its own Render *private service* from the Docker image `clamav/clamav:stable` (listen on port 3310; it needs a paid plan with at least 2 GB RAM). Then set `CLAMAV_HOST` to that service's internal host name. Upload the standard EICAR test string as a `.txt` file to confirm it is rejected (see below).
- **B. Demo only.** Set `ALLOW_APPROVE_WITHOUT_SCAN=true`. Moderators can then approve files without a scan. Use only for a short, supervised demonstration with trusted uploaders, and say so in your report. Set it back to `false` afterwards.
- **C. Videos only** for the demo. No setting needed.

EICAR test (harmless): create a text file whose only content is
`X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*`
Upload it as a class representative. Expected: the upload is rejected as infected.

## Step 6. E-mail (password reset)
Without a mail server, password-reset e-mails are only written to the server log. That is acceptable for a demo (an administrator can set a password in `/admin/`). For real use set `EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL` from any SMTP provider.

## Step 7. The daily job (optional)
`python manage.py expire_class_reps` ends expired class-representative access and sends reminders. Access still ends on the right day even without it (the date is checked at every upload), but the notices wait. A Render cron job costs a little; the block is in `render.yaml` commented out.

## Step 8. Check the deployment (copy this list into your report as manual tests)
1. `/health/` shows `{"status": "ok"}`.
2. Log in as administrator; `/admin/` opens.
3. Register a student; read the privacy page; log out and in again.
4. As a class representative: upload a PDF; as a moderator: scan result shown, approve (needs step 5 option A or B).
5. As another student: browse, open, **download** the file (this proves R2 storage works). Redeploy the service, then download again (this proves files survive a redeploy).
6. Hit `/accounts/register/` more than 10 times in an hour from one network: you should see "too many requests" (proves the shared rate limit).
7. Check the response headers of the home page contain `Strict-Transport-Security` and `X-Frame-Options: DENY`.

## Running the same checks locally
`python manage.py check --deploy` with the production settings reports only the HSTS-preload note (left off deliberately). To use PostgreSQL locally set `DATABASE_URL=postgres://user:pass@localhost:5432/dbname` and run `python manage.py test apps`.

## Environment variable reference
| Variable | Meaning |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod` in production |
| `DJANGO_SECRET_KEY` | generated by Render; never share |
| `DATABASE_URL` | given by the Render database |
| `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | your own domain(s), comma separated |
| `TRUSTED_PROXY_COUNT` | 1 on Render (how many proxies add to `X-Forwarded-For`) |
| `PRIVATE_STORAGE` | `s3` in production, `local` for a laptop |
| `R2_BUCKET`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | bucket access |
| `RESOURCE_SCANNER`, `CLAMAV_HOST`, `CLAMAV_PORT` | virus scanner |
| `ALLOW_APPROVE_WITHOUT_SCAN` | demo only, default false |
| `CONTACT_EMAIL` | shown on the privacy page |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | outgoing mail |
| `REDIS_URL` | optional; replaces the database cache for rate limits |
| `DJANGO_SUPERUSER_USERNAME`, `_EMAIL`, `_PASSWORD` | first administrator (remove the password after the first deploy) |
