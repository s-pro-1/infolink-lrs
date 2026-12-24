from .base import *  # noqa

DEBUG = False

if SECRET_KEY.startswith("dev-only"):
    raise RuntimeError("Set DJANGO_SECRET_KEY in production.")

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
TRUSTED_PROXY_COUNT = int(env("TRUSTED_PROXY_COUNT", "1"))
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_CONTENT_TYPE_NOSNIFF = True
CSRF_TRUSTED_ORIGINS = [o for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Render gives every web service a public host name; allow it without extra setup.
_render_host = env("RENDER_EXTERNAL_HOSTNAME", "")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)
    if not CSRF_TRUSTED_ORIGINS or f"https://{_render_host}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

# The platform's own health probe arrives over plain HTTP inside the platform network.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]

# Rate limits and login throttling need a cache that ALL gunicorn workers share, so the
# database is used (table created by `python manage.py createcachetable`). Set REDIS_URL
# instead if you later add Redis (also install the `redis` package).
if env("REDIS_URL", ""):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "lrs_cache"}}

EMAIL_HOST = env("EMAIL_HOST", "")
# Without a mail server, e-mails (password-reset links) are printed to the server log instead of failing.
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST
                 else "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", CONTACT_EMAIL or "no-reply@localhost")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = True

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# Uploaded files do NOT use this "default" storage: they use apps/resources/storage.py,
# which is a private folder or a private R2/S3 bucket depending on PRIVATE_STORAGE.

# DEMO ONLY. With no ClamAV daemon, a moderator cannot approve uploaded files (fail closed). Setting
# this to true lets moderators approve files whose scan was unavailable, which means files are NOT
# virus-checked. Leave it false for real use. (Videos need no scan and are unaffected.)
ALLOW_APPROVE_WITHOUT_SCAN = env_bool("ALLOW_APPROVE_WITHOUT_SCAN", False)
