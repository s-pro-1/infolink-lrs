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


def staff_counts(request):
    """Counts for the Manage menu badges. Lazy: queried only when a moderator's page uses them."""
    from django.utils.functional import SimpleLazyObject
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_moderator:
        return {}

    def users():
        from apps.accounts.user_admin import waiting_users
        return waiting_users(user).count()

    def reports():
        from apps.moderation.models import ResourceReport
        from apps.moderation.reports import scoped_reports
        return scoped_reports(user, ResourceReport.objects.filter(status="open")).count()

    def pending():
        from apps.moderation.services import scoped
        from apps.resources.models import Resource
        return scoped(user, Resource.objects.filter(status=Resource.Status.PENDING)).count()

    return {
        "nav_waiting_users": SimpleLazyObject(users),
        "nav_open_reports": SimpleLazyObject(reports),
        "nav_pending": SimpleLazyObject(pending),
        "nav_manage_total": SimpleLazyObject(lambda: users() + reports() + pending()),
    }
