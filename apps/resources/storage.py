"""Private file storage.

Two backends, chosen by settings (nothing else in the app changes):
- a folder on disk outside MEDIA_ROOT (default; local development), or
- a private S3-compatible bucket such as Cloudflare R2 (set PRIVATE_STORAGE=s3 and the
  R2_* variables; see docs/DEPLOY.md).

Either way files have NO public URL. They leave storage only through the download view,
which checks permissions first and streams the file through Django.
"""
import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import FileSystemStorage


class PrivateFileSystemStorage(FileSystemStorage):
    """Reads its folder from settings on every use (so tests can redirect it)
    and refuses to produce public URLs."""

    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        raise ValueError("Private files have no public URL; serve them through the download view.")


def _s3_storage_class():
    try:
        from storages.backends.s3 import S3Storage
    except ImportError as exc:  # pragma: no cover - only without django-storages installed
        raise ImproperlyConfigured("PRIVATE_STORAGE=s3 needs the django-storages[s3] package.") from exc

    class PrivateS3Storage(S3Storage):
        """Private bucket: never signs or exposes a public link."""

        def url(self, name, parameters=None, expire=None, http_method=None):
            raise ValueError("Private files have no public URL; serve them through the download view.")

    return PrivateS3Storage


def build_s3_storage():
    required = ("R2_BUCKET", "R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
    missing = [name for name in required if not getattr(settings, name, "")]
    if missing:
        raise ImproperlyConfigured("PRIVATE_STORAGE=s3 but these settings are empty: " + ", ".join(missing))
    client_config = None
    try:  # R2 rejects the extra checksums newer boto3 adds by default
        from botocore.config import Config
        client_config = Config(request_checksum_calculation="when_required",
                               response_checksum_validation="when_required")
    except (ImportError, TypeError):  # pragma: no cover - older botocore
        pass
    return _s3_storage_class()(
        bucket_name=settings.R2_BUCKET,
        endpoint_url=settings.R2_ENDPOINT_URL,
        access_key=settings.R2_ACCESS_KEY_ID,
        secret_key=settings.R2_SECRET_ACCESS_KEY,
        region_name=getattr(settings, "R2_REGION", "auto") or "auto",
        signature_version="s3v4",
        addressing_style="path",
        default_acl=None,        # R2 has no object ACLs; the bucket itself is private
        querystring_auth=True,
        file_overwrite=False,    # never replace an existing object with the same key
        object_parameters={"CacheControl": "private, no-store"},
        client_config=client_config,
    )


_storage = None


def get_private_storage():
    global _storage
    if _storage is None:
        _storage = build_s3_storage() if settings.PRIVATE_STORAGE == "s3" else PrivateFileSystemStorage()
    return _storage
