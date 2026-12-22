"""Rules for managing people: who may verify whom, upload-access requests, roles.

Scope rules (the heart of this file):
  * Administrator: everyone, and the only one who can change roles or deactivate.
  * Department moderator: students and lecturers of THEIR department.
  * Global moderator (no department set): students and lecturers of any department.
  * Nobody can manage administrators or moderators from the web page except an administrator.
"""
from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.core import audit
from apps.notifications import services as notifications
from apps.notifications.models import Notification

from .models import UploadRequest, User


class ManageError(Exception):
    """Raised with a message that is safe to show to the staff member."""


def is_manager(user):
    return user.is_authenticated and user.is_active and user.is_moderator


def _in_department(qs, department_id):
    return qs.filter(Q(student_profile__department_id=department_id)
                     | Q(lecturer_profile__department_id=department_id))


def manageable_users(actor):
    """The accounts this staff member may see on the Manage users page."""
    if not is_manager(actor):
        return User.objects.none()
    if actor.is_platform_admin:
        return User.objects.all()
    people = User.objects.filter(role__in=[User.Role.STUDENT, User.Role.LECTURER])
    if actor.moderator_department_id:
        people = _in_department(people, actor.moderator_department_id)
    return people


def can_manage(actor, target):
    return manageable_users(actor).filter(pk=target.pk).exists() and target.pk != actor.pk


def waiting_users(actor):
    """Accounts that need a decision: unverified lecturers, students with a pending
    upload request, and (only if approval is required) unverified students."""
    from django.conf import settings
    pending = UploadRequest.objects.filter(user=OuterRef("pk"), status=UploadRequest.Status.PENDING)
    cond = Q(role=User.Role.LECTURER, is_verified=False) | Exists(pending)
    if settings.REQUIRE_STUDENT_APPROVAL:
        cond |= Q(role=User.Role.STUDENT, is_verified=False)
    return manageable_users(actor).filter(is_active=True).filter(cond).distinct()


def _require_manage(actor, target):
    if not can_manage(actor, target):
        raise ManageError("You cannot manage this account.")


def current_reps(department_id, section, exclude_user=None):
    """Active class representatives of one department section (section compared
    ignoring case and spaces at the ends)."""
    qs = User.objects.filter(
        is_class_rep=True, is_active=True, student_profile__department_id=department_id,
        student_profile__section__iexact=(section or "").strip())
    qs = qs.filter(Q(rep_until__isnull=True) | Q(rep_until__gte=timezone.localdate()))
    return qs.exclude(pk=exclude_user.pk) if exclude_user else qs


def _end_rep(user, actor, replaced_by=None):
    user.is_class_rep, user.rep_until, user.rep_reminded = False, None, False
    user.save(update_fields=["is_class_rep", "rep_until", "rep_reminded"])
    if replaced_by:
        audit.record(actor, "account.replace_rep", user, f"replaced by {replaced_by.username}")
        notifications.notify(user, Notification.Kind.ACCOUNT, "Upload access handed over",
                             "A new class representative was approved for your section, so your upload access has ended. Thank you for your work.")
    else:
        audit.record(actor, "account.revoke_rep", user, user.username)
        notifications.notify(user, Notification.Kind.ACCOUNT, "Upload access removed",
                             "Your upload access was removed. Contact your department moderator for details.")


# ------------------------------------------------------------------ student requests
def request_upload_access(user, student_id, section, note):
    if not user.is_student:
        raise ManageError("Only students can request upload access. Lecturers are verified directly.")
    if user.rep_active and not user.renewal_due:
        raise ManageError("You already have upload access.")
    if not user.has_access:
        raise ManageError("Your account must be approved before you can request upload access.")
    profile = user.student_profile
    if not profile.department_id:
        raise ManageError("Choose your department in your profile first, so the right moderator can check you.")
    student_id, section = (student_id or "").strip(), (section or "").strip()
    if not student_id or not section:
        raise ManageError("Please enter your student ID and your section or class.")
    if UploadRequest.objects.filter(user=user, status=UploadRequest.Status.PENDING).exists():
        raise ManageError("You already have a request waiting for review.")
    profile.student_id, profile.section = student_id[:30], section[:30]
    profile.save(update_fields=["student_id", "section"])
    req = UploadRequest.objects.create(user=user, note=(note or "").strip()[:300])
    audit.record(user, "account.upload_request", user, f"{student_id} / {section}")
    return req


def approve_request(req, actor, replace_ids=()):
    """Approve a class rep request (or a renewal). If the section is full, the
    moderator must say which current rep(s) this person replaces."""
    _require_manage(actor, req.user)
    if req.status != UploadRequest.Status.PENDING:
        raise ManageError("This request has already been decided.")
    user = req.user
    profile = user.student_profile
    others = list(current_reps(profile.department_id, profile.section, exclude_user=user))
    wanted = set(replace_ids)
    replaced = [r for r in others if r.pk in wanted]
    if len(replaced) != len(wanted):
        raise ManageError("You can only replace current class representatives of the same section.")
    limit = settings.CLASS_REP_MAX_PER_SECTION
    if len(others) - len(replaced) >= limit:
        raise ManageError(f"This section already has {len(others)} class representative(s) (maximum {limit}). "
                          "Choose which one this student replaces.")
    for old in replaced:
        _end_rep(old, actor, replaced_by=user)
    user.is_verified, user.is_class_rep = True, True
    user.rep_until = timezone.localdate() + timedelta(days=settings.CLASS_REP_VALID_DAYS)
    user.rep_reminded = False
    user.save(update_fields=["is_verified", "is_class_rep", "rep_until", "rep_reminded"])
    req.status, req.decided_by, req.decided_at = UploadRequest.Status.APPROVED, actor, timezone.now()
    req.save(update_fields=["status", "decided_by", "decided_at"])
    audit.record(actor, "account.approve_rep", user, user.username)
    notifications.notify(user, Notification.Kind.ACCOUNT, "Upload access approved",
                         f"You can upload materials for your department until {user.rep_until:%d %b %Y}.",
                         "/resources/upload/")


def reject_request(req, actor, reason):
    _require_manage(actor, req.user)
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ManageError("Please give a reason of at least a few words.")
    if req.status != UploadRequest.Status.PENDING:
        raise ManageError("This request has already been decided.")
    req.status, req.decided_by, req.decided_at = UploadRequest.Status.REJECTED, actor, timezone.now()
    req.decision_reason = reason[:300]
    req.save(update_fields=["status", "decided_by", "decided_at", "decision_reason"])
    audit.record(actor, "account.reject_rep", req.user, reason)
    notifications.notify(req.user, Notification.Kind.ACCOUNT, "Upload access not approved",
                         f"Reason: {reason}", "/accounts/profile/")


# ------------------------------------------------------------------ direct actions
def verify_user(target, actor):
    """Verify a lecturer (or a student when approval is required)."""
    _require_manage(actor, target)
    if target.is_verified:
        raise ManageError("This account is already verified.")
    target.is_verified = True
    target.save(update_fields=["is_verified"])
    audit.record(actor, "account.verify", target, target.username)
    notifications.notify(target, Notification.Kind.ACCOUNT, "Your account is verified",
                         "An administrator or moderator has verified your account.", "/dashboard/")


def revoke_class_rep(target, actor):
    _require_manage(actor, target)
    if not target.is_class_rep:
        raise ManageError("This student is not a class representative.")
    _end_rep(target, actor)


def _admin_only(actor):
    if not (actor.is_active and actor.is_platform_admin):
        raise ManageError("Only an administrator can do this.")


def set_active(target, actor, active):
    _admin_only(actor)
    if target.pk == actor.pk or target.is_superuser:
        raise ManageError("You cannot change this account.")
    target.is_active = bool(active)
    target.save(update_fields=["is_active"])
    audit.record(actor, "account.activate" if active else "account.deactivate", target, target.username)


def set_role(target, actor, role, department=None):
    """Administrator only. Roles settable from the web: student, lecturer, moderator.
    The administrator role is created only with `createsuperuser`."""
    _admin_only(actor)
    if target.pk == actor.pk or target.is_superuser or target.role == User.Role.ADMIN:
        raise ManageError("You cannot change this account.")
    if role not in (User.Role.STUDENT, User.Role.LECTURER, User.Role.MODERATOR):
        raise ManageError("Choose student, lecturer or moderator.")
    target.role = role
    target.moderator_department = department if role == User.Role.MODERATOR else None
    if role != User.Role.STUDENT:
        target.is_class_rep, target.rep_until = False, None
    if role == User.Role.MODERATOR:
        target.is_verified = True
    target.save(update_fields=["role", "moderator_department", "is_class_rep", "rep_until", "is_verified"])
    audit.record(actor, "account.set_role", target, f"{role} / {department or 'all departments'}")
