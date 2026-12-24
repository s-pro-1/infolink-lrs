from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render

from apps.recommendations import engine, tracking
from apps.resources.models import Resource


def home(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    return render(request, "core/home.html")


def privacy(request):
    return render(request, "core/privacy.html")


def acceptable_use(request):
    return render(request, "core/acceptable_use.html")


def about(request):
    return render(request, "core/about.html")


@login_required
def analytics(request):
    """Usage and moderation numbers for staff. Department moderators see their own department only."""
    from . import analytics as stats
    if not (request.user.is_active and request.user.is_moderator):
        raise PermissionDenied
    days = request.GET.get("days", "30")
    days = int(days) if days in ("7", "30", "90") else 30
    data = stats.gather(request.user, days)
    scope = None
    if data["scope_department"]:
        from apps.academics.models import Department
        scope = Department.objects.filter(pk=data["scope_department"]).first()
    return render(request, "core/analytics.html", {"d": data, "scope": scope, "ranges": (7, 30, 90)})


@login_required
def dashboard(request):
    """Home page after login: recommendations first for students, quick actions for staff."""
    user = request.user
    ctx = {"enrolled": [], "awaiting_approval": not user.has_access}
    if user.is_student:
        enrolled = [e.course for e in user.enrollments.select_related("course").order_by("course__code")]
        profile = getattr(user, "student_profile", None)
        steps = [
            {"label": "Choose your department and program",
             "done": bool(profile and profile.department_id and profile.program_id)},
            {"label": "Pick the courses you take", "done": bool(enrolled)},
            {"label": "Add topics you are interested in", "done": bool(profile and profile.interests.strip())},
        ]
        done = sum(s["done"] for s in steps)
        ctx["renewal_due"] = user.is_class_rep and user.renewal_due
        ctx["upload_request_pending"] = user.upload_requests.filter(status="pending").exists()
        ctx.update(
            enrolled=enrolled, steps=steps, steps_done=done,
            steps_percent=round(100 * done / len(steps)),
            show_checklist=done < len(steps),
        )
        if user.has_access:
            rec = engine.build_context(user)
            picks = engine.recommended_for_you(user, 8)
            vids = engine.recommended_videos(user, 4)
            seen = {r.pk for r in picks} | {r.pk for r in vids}
            fresh = [r for r in engine.resources_for_courses(user, 12) if r.pk not in seen][:4]
            tracking.record_impressions(user, picks, "foryou")
            tracking.record_impressions(user, vids, "videos")
            tracking.record_impressions(user, fresh, "courses")
            ctx.update(
                picks=picks, video_picks=vids, course_materials=fresh,
                cold_start=not (rec.has_profile_signals or rec.has_behavior_signals),
            )
    elif user.has_access:
        recent = engine.recently_added(4)
        tracking.record_impressions(user, recent, "recent")
        ctx["recent"] = recent
    if user.is_moderator:
        from apps.accounts.user_admin import waiting_users
        ctx["waiting_users"] = waiting_users(user).count()
        from apps.moderation.models import ResourceReport
        from apps.moderation.reports import scoped_reports
        ctx["open_reports"] = scoped_reports(user, ResourceReport.objects.filter(status="open")).count()
        from apps.moderation.services import scoped
        ctx["pending_count"] = scoped(user, Resource.objects.filter(status=Resource.Status.PENDING)).count()
    return render(request, "core/dashboard.html", ctx)


def health(request):
    """Liveness/readiness probe for the hosting platform."""
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        return JsonResponse({"status": "ok"})
    except Exception:  # noqa: BLE001 - any DB failure means not ready
        return JsonResponse({"status": "database unavailable"}, status=503)
