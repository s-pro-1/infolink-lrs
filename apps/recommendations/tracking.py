"""Recording impressions, clicks and views. Everything is de-duplicated so one
page refresh does not inflate the numbers."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import RecommendationInteraction as RI

SOURCES = {"foryou", "videos", "related", "courses", "popular", "recent"}
DEDUPE = timedelta(hours=24)


def record_view(user, resource):
    """The user opened an approved resource that is not their own."""
    if not user.is_authenticated or not resource.is_approved or resource.uploader_id == user.id:
        return False
    since = timezone.now() - DEDUPE
    if RI.objects.filter(user=user, resource=resource, kind=RI.Kind.VIEW, created_at__gte=since).exists():
        return False
    RI.objects.create(user=user, resource=resource, kind=RI.Kind.VIEW)
    return True


def record_click(user, resource, source):
    """The user arrived from a recommendation block. Unknown sources are ignored."""
    if source not in SOURCES or not user.is_authenticated or not resource.is_approved:
        return False
    since = timezone.now() - DEDUPE
    if RI.objects.filter(user=user, resource=resource, kind=RI.Kind.CLICK, source=source,
                         created_at__gte=since).exists():
        return False
    RI.objects.create(user=user, resource=resource, kind=RI.Kind.CLICK, source=source)
    return True


def record_impressions(user, resources, source):
    """Log that these resources were shown (once per 24h per block)."""
    if source not in SOURCES or not user.is_authenticated:
        return 0
    resources = list(resources)
    if not resources:
        return 0
    since = timezone.now() - DEDUPE
    already = set(RI.objects.filter(user=user, kind=RI.Kind.IMPRESSION, source=source,
                                    resource__in=resources, created_at__gte=since)
                  .values_list("resource_id", flat=True))
    new = [RI(user=user, resource=r, kind=RI.Kind.IMPRESSION, source=source)
           for r in resources if r.pk not in already]
    RI.objects.bulk_create(new)
    return len(new)


def purge_old(days=None):
    days = settings.INTERACTION_RETENTION_DAYS if days is None else days
    deleted, _ = RI.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    return deleted
