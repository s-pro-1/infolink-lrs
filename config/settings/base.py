"""Shared settings. Environment-specific values live in dev.py / prod.py."""
import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, str(default))).lower() in ("1", "true", "yes", "on")


SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = False
ALLOWED_HOSTS = [h for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.accounts",
    "apps.academics",
    "apps.resources",
    "apps.moderation",
    "apps.interactions",
    "apps.notifications",
    "apps.recommendations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "apps.accounts.middleware.RateLimitMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.accounts.middleware.PendingApprovalMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.accounts.middleware.PermissionsPolicyMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.branding",
                "apps.core.context_processors.staff_counts",
                "apps.notifications.context_processors.unread",
                "apps.interactions.context_processors.bookmarks",
            ],
        },
    },
]

# SQLite by default so local development needs nothing installed.
# Set DATABASE_URL (e.g. a Render PostgreSQL URL) to use PostgreSQL.
DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=600
    )
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "core:home"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Addis_Ababa"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- Resource uploads -------------------------------------------------------
# Private folder: never served by the web server or MEDIA_URL. Files leave it
# only through Django views that check permissions. Replaced by private cloud
# storage at deployment (see apps/resources/storage.py).
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))
# "local" (folder above) or "s3" (private S3-compatible bucket, e.g. Cloudflare R2).
PRIVATE_STORAGE = env("PRIVATE_STORAGE", "local")
R2_BUCKET = env("R2_BUCKET", "")
R2_ENDPOINT_URL = env("R2_ENDPOINT_URL", "")  # https://<account id>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID = env("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = env("R2_SECRET_ACCESS_KEY", "")
R2_REGION = env("R2_REGION", "auto")
MAX_UPLOAD_MB = int(env("MAX_UPLOAD_MB", "20"))
UPLOADS_PER_HOUR = int(env("UPLOADS_PER_HOUR", "20"))

# Videos: try to fill the title from YouTube's public oEmbed endpoint (fails soft).
VIDEO_FETCH_TITLES = env_bool("VIDEO_FETCH_TITLES", True)

# Malware scanning. Leave RESOURCE_SCANNER empty when no scanner is available:
# files then stay "pending" and unscanned (never marked safe).
RESOURCE_SCANNER = env("RESOURCE_SCANNER", "")  # e.g. apps.resources.scanning.ClamAVScanner
CLAMAV_HOST = env("CLAMAV_HOST", "")
CLAMAV_PORT = int(env("CLAMAV_PORT", "3310"))
CLAMAV_UNIX_SOCKET = env("CLAMAV_UNIX_SOCKET", "")
CLAMAV_TIMEOUT = int(env("CLAMAV_TIMEOUT", "20"))
# Moderators may approve a file whose scan was unavailable. Development only.
ALLOW_APPROVE_WITHOUT_SCAN = False

# When True, students must also be verified (by an administrator or their department
# moderator) before they can read material. When False (default) any registered
# student can browse; only upload access (class representatives, lecturers) is gated.
REQUIRE_STUDENT_APPROVAL = env_bool("REQUIRE_STUDENT_APPROVAL", False)

# Class representatives: access lasts this many days (renewable), and each
# department section may have at most this many active representatives.
CLASS_REP_VALID_DAYS = int(env("CLASS_REP_VALID_DAYS", "365"))
CLASS_REP_MAX_PER_SECTION = int(env("CLASS_REP_MAX_PER_SECTION", "2"))
CLASS_REP_RENEW_WINDOW_DAYS = 30   # a rep may ask for renewal when this close to the end

# ---- Hardening
# (attempts, seconds) allowed per visitor address for these public POST forms.
RATE_LIMITS_ENABLED = True
RATE_LIMITS = {
    "/accounts/register/": (10, 3600),
    "/accounts/password/reset/": (5, 3600),
    "/admin/login/": (10, 300),
}
# How many proxies sit in front of the app (Render = 1). 0 on a laptop.
TRUSTED_PROXY_COUNT = int(env("TRUSTED_PROXY_COUNT", "0"))
X_FRAME_OPTIONS = "DENY"
# Not "same-origin": YouTube embeds refuse to play without a referrer.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7  # stay signed in for one week
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# Shown on the privacy / acceptable-use pages. Set to a real mailbox at Infolink.
CONTACT_EMAIL = env("CONTACT_EMAIL", "")

# Reports: how many reports one person may file per day.
REPORTS_PER_DAY = int(env("REPORTS_PER_DAY", "10"))

# ---- Recommendations ---------------------------------------------------------
# Every number below is a tunable weight, not a hidden rule. Change them here
# (or in the environment-specific settings file) and the ranking changes.
RECOMMENDATION_WEIGHTS = {
    "course": 40,        # resource belongs to a course the student takes
    "program": 25,       # course belongs to the student's program
    "department": 15,    # course belongs to the student's department
    "level": 10,         # course level equals the student's current level
    "interest": 8,       # per interest keyword found in the title/tags/description
    "interest_cap": 3,   # at most this many interest matches are counted
    "behavior": 2.0,     # multiplier for affinity learned from bookmarks/ratings/downloads/views
    "popularity": 5,     # maximum points from downloads + views (log scale)
    "recency": 5,        # maximum points for a brand-new resource
    "recency_days": 60,  # after this many days the recency bonus is zero
    "quality": 4,        # maximum points from the Bayesian rating score
}
RECOMMENDATION_CANDIDATES = 500
INTERACTION_RETENTION_DAYS = 180   # impressions/clicks older than this are purged

# Institution branding is configuration, not hardcoded identity.
# Added to the stylesheet link so a browser never keeps showing an old stylesheet after an update.
try:
    ASSET_VERSION = str(int((BASE_DIR / "static" / "css" / "app.css").stat().st_mtime))
except OSError:
    ASSET_VERSION = "1"
PLATFORM_NAME = env("PLATFORM_NAME", "Learning Resource Hub")
INSTITUTION_NAME = env("INSTITUTION_NAME", "Infolink University College")
PRIMARY_COLOR = env("PRIMARY_COLOR", "#1f4e79")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
