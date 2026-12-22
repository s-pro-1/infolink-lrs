"""Rules for user reports. Views stay thin and call these."""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core import audit
from apps.notifications import services as notifications
from apps.notifications.models import Notification

from . import services as mod
from .models import ResourceReport

R = ResourceReport


class ReportError(Exception):
    """Raised with a message that is safe to show to the user."""


def scoped_reports(user, qs=None):
    qs = R.objects.all() if qs is None else qs
    if user.is_platform_admin or user.moderator_department_id is None:
        return qs
    return qs.filter(resource__course__department_id=user.moderator_department_id)


def block_reason(user, resource):
    """Why this user may not report this resource, or '' when they may."""
    if not user.is_authenticated or not user.has_access:
        return "Sign in with an approved account to report a problem."
    if not resource.is_approved:
        return "Only shared material can be reported."
    if resource.uploader_id == user.id:
        return "This is your own upload. Use My uploads to manage it."
    if R.objects.filter(resource=resource, reporter=user, status=R.Status.OPEN).exists():
        return "You already reported this and it is waiting for a moderator."
    return ""


def create_report(user, resource, reason, details):
    problem = block_reason(user, resource)
    if problem:
        raise ReportError(problem)
    if reason not in R.Reason.values:
        raise ReportError("Choose what is wrong with this material.")
    since = timezone.now() - timedelta(days=1)
    if R.objects.filter(reporter=user, created_at__gte=since).count() >= settings.REPORTS_PER_DAY:
        raise ReportError("You have sent many reports today. Please try again tomorrow.")
    details = (details or "").strip()[:500]
    if reason == R.Reason.OTHER and len(details) < 5:
        raise ReportError("Please describe the problem in a few words.")
    report = R.objects.create(resource=resource, reporter=user, reason=reason, details=details)
    audit.record(user, "report.create", resource, reason)
    return report


@transaction.atomic
def handle_report(report, moderator, action, note=""):
    """action: dismiss (nothing wrong), resolve (handled, material stays), hide (hide the material)."""
    if not moderator.moderates_department(report.resource.course.department_id):
        raise ReportError("This report belongs to another department.")
    if report.status != R.Status.OPEN:
        raise ReportError("This report was already handled.")
    note = (note or "").strip()
    if action not in ("dismiss", "resolve", "hide"):
        raise ReportError("Choose what to do with this report.")
    if action in ("resolve", "hide") and len(note) < 5:
        raise ReportError("Please write a short note about what was done.")
    resource = report.resource
    if action == "hide":
        try:
            mod.hide(resource, moderator)
        except mod.ModerationError as exc:
            raise ReportError(str(exc))
        notifications.notify(resource.uploader, Notification.Kind.REPORT, f"Hidden after a report: {resource.title}",
                             f"A moderator hid this material. Note: {note}")
    report.status = R.Status.DISMISSED if action == "dismiss" else R.Status.RESOLVED
    report.handled_by, report.handled_at = moderator, timezone.now()
    report.outcome = (note or "No problem found.")[:300]
    report.save(update_fields=["status", "handled_by", "handled_at", "outcome"])
    audit.record(moderator, f"report.{action}", resource, note or "dismissed")
    # other open reports about the same item are closed together with a hide
    if action == "hide":
        for other in R.objects.filter(resource=resource, status=R.Status.OPEN):
            other.status, other.handled_by, other.handled_at = R.Status.RESOLVED, moderator, timezone.now()
            other.outcome = "The material was hidden."
            other.save(update_fields=["status", "handled_by", "handled_at", "outcome"])
            notifications.notify(other.reporter, Notification.Kind.REPORT, "Your report was handled",
                                 "The material you reported was hidden. Thank you.")
    notifications.notify(report.reporter, Notification.Kind.REPORT, "Your report was reviewed",
                         {"dismiss": "A moderator checked it and found no problem.",
                          "resolve": f"A moderator handled it: {note}",
                          "hide": "The material was hidden. Thank you for telling us."}[action])
