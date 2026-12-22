from django.conf import settings


def branding(request):
    return {
        "PLATFORM_NAME": settings.PLATFORM_NAME,
        "INSTITUTION_NAME": settings.INSTITUTION_NAME,
        "PRIMARY_COLOR": settings.PRIMARY_COLOR,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "ASSET_VERSION": settings.ASSET_VERSION,
        "RETENTION_DAYS": settings.INTERACTION_RETENTION_DAYS,
        "MAX_UPLOAD_MB": settings.MAX_UPLOAD_MB,
    }
