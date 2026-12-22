"""Numbers for the analytics page. Read-only; every query is limited to what the viewer may see.

A department moderator sees only their own department. An administrator (or a moderator
without a department) sees everything. Personal data is never returned: only counts and titles.
"""
from datetime import timedelta

from django.db.models import Avg, Count, ExpressionWrapper, F, DurationField, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone

from apps.accounts.models import User
from apps.moderation.models import ResourceReport
from apps.recommendations.models import RecommendationInteraction as RI
from apps.resources.models import Resource, ResourceDownload

TOP_N = 5
MIN_RATINGS = 3


def _scope_dept(user):
    """Department id the viewer is limited to, or None for the whole platform."""
    if user.is_platform_admin:
        return None
    return user.moderator_department_id


def _bars(rows, label_key="label", value_key="n"):
    """Add a width percentage so templates can draw plain CSS bars."""
    rows = list(rows)
    top = max((r[value_key] for r in rows), default=0) or 1
    for r in rows:
        r["pct"] = round(100 * r[value_key] / top)
    return rows


def weekly_counts(qs, field, since):
    """Counts per week (Monday start, local time) from `since` until now, with zeros filled in."""
    found = {timezone.localtime(row["w"]).date(): row["n"] for row in
             qs.filter(**{f"{field}__gte": since}).annotate(w=TruncWeek(field)).values("w").annotate(n=Count("pk"))}
    first = timezone.localtime(since).date()
    day = first - timedelta(days=first.weekday())
    today = timezone.localdate()
    out = []
    while day <= today:
        out.append({"label": day.strftime("%d %b"), "n": found.get(day, 0)})
        day += timedelta(weeks=1)
    return _bars(out)


def gather(user, days=30):
    now = timezone.now()
    since = now - timedelta(days=days)
    dept = _scope_dept(user)
    
    resources = Resource.objects.all()
    downloads = ResourceDownload.objects.all()
    reports = ResourceReport.objects.all()
    recs = RI.objects.all()
    if dept:
        resources = resources.filter(course__department_id=dept)
        downloads = downloads.filter(resource__course__department_id=dept)
        reports = reports.filter(resource__course__department_id=dept)
        recs = recs.filter(resource__course__department_id=dept)

    status = {row["status"]: row["n"] for row in resources.values("status").annotate(n=Count("pk"))}
    by_status = [{"label": label, "n": status.get(value, 0)} for value, label in Resource.Status.choices]

    approved = resources.filter(status=Resource.Status.APPROVED)
    top_downloaded = [
        {"label": r["resource__title"], "sub": r["resource__course__code"], "n": r["n"]} for r in
        downloads.filter(created_at__gte=since, resource__status=Resource.Status.APPROVED)
        .values("resource__title", "resource__course__code")
        .annotate(n=Count("pk")).order_by("-n")[:TOP_N]]
    top_viewed = [{"label": r.title, "sub": r.course.code, "n": r.view_count}
                  for r in approved.select_related("course").filter(view_count__gt=0).order_by("-view_count")[:TOP_N]]
    top_rated = [{"label": r.title, "sub": f"{r.rating_count} ratings", "n": round(r.avg_rating, 1)}
                 for r in approved.filter(rating_count__gte=MIN_RATINGS).order_by("-rating_score")[:TOP_N]]

    by_course = _bars(
        {"label": r["course__code"], "n": r["n"]} for r in
        approved.values("course__code").annotate(n=Count("pk")).order_by("-n")[:8])
    by_category = _bars(
        {"label": r["category__name"], "n": r["n"]} for r in
        approved.values("category__name").annotate(n=Count("pk")).order_by("-n")[:8])
    by_department = [] if dept else _bars(
        {"label": r["course__department__name"], "n": r["n"]} for r in
        approved.values("course__department__name").annotate(n=Count("pk")).order_by("-n")[:8])

    turnaround = resources.filter(reviewed_at__isnull=False, reviewed_at__gte=since).exclude(
        status=Resource.Status.PENDING).annotate(
        took=ExpressionWrapper(F("reviewed_at") - F("created_at"), output_field=DurationField())
    ).aggregate(avg=Avg("took"))["avg"]
    oldest = resources.filter(status=Resource.Status.PENDING).order_by("created_at").first()

    ctr = []
    for row in recs.filter(created_at__gte=since).values("source").annotate(
            shown=Count("pk", filter=Q(kind=RI.Kind.IMPRESSION)),
            clicked=Count("pk", filter=Q(kind=RI.Kind.CLICK))).order_by("-shown"):
        ctr.append({"label": row["source"] or "other", "shown": row["shown"], "clicked": row["clicked"],
                    "rate": round(100 * row["clicked"] / row["shown"], 1) if row["shown"] else None})

    data = {
        "days": days, "scope_department": dept, "since": since,
        "totals": {
            "approved": status.get("approved", 0), "pending": status.get("pending", 0),
            "uploads": resources.filter(created_at__gte=since).count(),
            "downloads": downloads.filter(created_at__gte=since).count(),
            "open_reports": reports.filter(status="open").count(),
        },
        "by_status": _bars(by_status),
        "uploads_weekly": weekly_counts(resources, "created_at", since),
        "downloads_weekly": weekly_counts(downloads, "created_at", since),
        "top_downloaded": _bars(top_downloaded), "top_viewed": _bars(top_viewed), "top_rated": top_rated,
        "min_ratings": MIN_RATINGS,
        "by_course": by_course, "by_category": by_category, "by_department": by_department,
        "turnaround_hours": round(turnaround.total_seconds() / 3600, 1) if turnaround else None,
        "oldest_pending": oldest,
        "oldest_pending_days": (now - oldest.created_at).days if oldest else None,
        "rec_ctr": ctr,
    }
    if user.is_platform_admin:
        roles = {r["role"]: r["n"] for r in User.objects.filter(is_active=True).values("role").annotate(n=Count("pk"))}
        data["users"] = {
            "by_role": _bars({"label": label, "n": roles.get(value, 0)} for value, label in User.Role.choices),
            "class_reps": User.objects.filter(is_class_rep=True, is_active=True).count(),
            "new": User.objects.filter(date_joined__gte=since).count(),
        }
    return data
