"""The 'Manage users' pages for administrators and moderators."""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.academics.models import Department

from . import user_admin as ua
from .models import UploadRequest, User


def manager_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not ua.is_manager(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


TABS = [("waiting", "Waiting"), ("students", "Students"), ("reps", "Class reps"),
        ("lecturers", "Lecturers"), ("staff", "Staff")]


@manager_required
def manage_list(request):
    actor = request.user
    show = request.GET.get("show", "waiting")
    tabs = [t for t in TABS if t[0] != "staff" or actor.is_platform_admin]
    if show not in dict(tabs):
        show = "waiting"
    people = ua.manageable_users(actor)
    qs = {
        "waiting": ua.waiting_users(actor),
        "students": people.filter(role=User.Role.STUDENT),
        "reps": people.filter(is_class_rep=True),
        "lecturers": people.filter(role=User.Role.LECTURER),
        "staff": people.filter(role__in=[User.Role.MODERATOR, User.Role.ADMIN]),
    }[show]
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                       | Q(email__icontains=q) | Q(student_profile__student_id__icontains=q))
    qs = qs.select_related("student_profile__department", "lecturer_profile__department").order_by("-date_joined")
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "accounts/manage_list.html", {
        "page": page, "show": show, "tabs": tabs, "q": q, "waiting_count": ua.waiting_users(actor).count()})


@manager_required
def manage_detail(request, pk):
    target = get_object_or_404(ua.manageable_users(request.user).select_related(
        "student_profile__department", "student_profile__program", "student_profile__campus",
        "lecturer_profile__department", "moderator_department"), pk=pk)  # out of scope -> 404
    pending = target.upload_requests.filter(status=UploadRequest.Status.PENDING).first()
    section_reps = []
    if pending and target.is_student and target.student_profile.department_id:
        sp = target.student_profile
        section_reps = list(ua.current_reps(sp.department_id, sp.section, exclude_user=target))
    return render(request, "accounts/manage_detail.html", {
        "target": target, "pending": pending, "section_reps": section_reps,
        "rep_limit": settings.CLASS_REP_MAX_PER_SECTION, "section_full": len(section_reps) >= settings.CLASS_REP_MAX_PER_SECTION, "history": target.upload_requests.exclude(pk=getattr(pending, "pk", None)),
        "courses": [e.course for e in target.enrollments.select_related("course")] if target.is_student else [],
        "is_self": target.pk == request.user.pk, "is_admin": request.user.is_platform_admin,
        "departments": Department.objects.order_by("name"),
        "role_choices": [(User.Role.STUDENT, "Student"), (User.Role.LECTURER, "Lecturer"), (User.Role.MODERATOR, "Moderator")],
    })


@manager_required
@require_POST
def manage_action(request, pk):
    actor = request.user
    target = get_object_or_404(ua.manageable_users(actor), pk=pk)
    action, post = request.POST.get("action", ""), request.POST
    try:
        if action == "verify":
            ua.verify_user(target, actor)
            messages.success(request, f"{target} is now verified.")
        elif action in ("approve_request", "reject_request"):
            req = get_object_or_404(UploadRequest, pk=post.get("request_id", 0), user=target)
            if action == "approve_request":
                ua.approve_request(req, actor, [int(x) for x in post.getlist("replace") if x.isdigit()])
                messages.success(request, f"{target} is now a class representative.")
            else:
                ua.reject_request(req, actor, post.get("reason", ""))
                messages.success(request, "Request rejected. The student can see your reason.")
        elif action == "revoke_rep":
            ua.revoke_class_rep(target, actor)
            messages.success(request, "Upload access removed.")
        elif action in ("deactivate", "activate"):
            ua.set_active(target, actor, action == "activate")
            messages.success(request, "Account activated." if action == "activate" else "Account deactivated.")
        elif action == "set_role":
            raw = post.get("department", "")
            dept = Department.objects.filter(pk=raw).first() if raw.isdigit() else None
            if post.get("role") == User.Role.MODERATOR and dept is None and raw != "all":
                raise ua.ManageError("Choose the department this moderator will review, or 'All departments'.")
            ua.set_role(target, actor, post.get("role"), dept)
            messages.success(request, "Role updated.")
        else:
            raise ua.ManageError("Unknown action.")
    except ua.ManageError as exc:
        messages.error(request, str(exc))
    return redirect("accounts:manage_detail", pk=pk)


@login_required
def request_access(request):
    from django import forms

    class UploadAccessForm(forms.Form):
        student_id = forms.CharField(label="Student ID number", max_length=30)
        section = forms.CharField(label="Your section or class", max_length=30,
                                  help_text="For example: Year 3 Section 1")
        note = forms.CharField(label="Why you are the class representative (optional)", required=False,
                               max_length=300, widget=forms.Textarea(attrs={"rows": 3}))

    user = request.user
    if not user.is_student:
        messages.info(request, "Only students request upload access. Lecturers are verified by staff.")
        return redirect("core:dashboard")
    profile = getattr(user, "student_profile", None)
    form = UploadAccessForm(request.POST or None, initial={
        "student_id": getattr(profile, "student_id", ""), "section": getattr(profile, "section", "")})
    if request.method == "POST" and form.is_valid():
        try:
            ua.request_upload_access(user, **form.cleaned_data)
            messages.success(request, "Request sent. Your department moderator will check it.")
            return redirect("core:dashboard")
        except ua.ManageError as exc:
            messages.error(request, str(exc))
    pending = user.upload_requests.filter(status=UploadRequest.Status.PENDING).exists()
    last = user.upload_requests.exclude(status=UploadRequest.Status.PENDING).first()
    return render(request, "accounts/request_access.html", {"form": form, "pending": pending, "last": last})
