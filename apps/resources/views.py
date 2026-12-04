from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.academics.models import Course, Department

from .forms import ResourceUploadForm, VideoSubmitForm
from .models import Resource, ResourceCategory, ResourceDownload
from .services import create_resource, create_video

SORT_CHOICES = [("new", "Newest"), ("popular", "Most popular")]


def _listing(request, fixed_kind=None):
    """Shared by Browse (documents and videos) and Videos. Approved items only:
    pending, rejected and hidden items never appear in any list."""
    get = request.GET
    kind = fixed_kind or (get.get("kind") if get.get("kind") in ("document", "video") else "")
    q = get.get("q", "").strip()
    chosen = {name: get.get(name, "") for name in ("course", "category", "department")}
    sort = get.get("sort") if get.get("sort") in dict(SORT_CHOICES) else "new"

    qs = Resource.objects.approved().select_related("course", "category").prefetch_related("tags")
    if kind:
        qs = qs.filter(kind=kind)
    qs = qs.search(q)
    if chosen["course"].isdigit():
        qs = qs.filter(course_id=chosen["course"])
    if chosen["category"].isdigit():
        qs = qs.filter(category_id=chosen["category"])
    if chosen["department"].isdigit():
        qs = qs.filter(course__department_id=chosen["department"])
    if sort == "popular":  # downloads for documents, views for videos
        qs = qs.annotate(popularity=F("download_count") + F("view_count")).order_by("-popularity", "-created_at")
    else:
        qs = qs.order_by("-created_at")

    page = Paginator(qs, 12).get_page(get.get("page"))
    params = get.copy()
    params.pop("page", None)
    is_videos = fixed_kind == "video"
    return render(request, "resources/browse.html", {
        "page": page, "q": q, "chosen": chosen, "kind": kind, "sort": sort, "sort_choices": SORT_CHOICES,
        "is_videos": is_videos, "heading": "Video tutorials" if is_videos else "Browse materials",
        "courses": Course.objects.filter(is_active=True).order_by("code"),
        "categories": ResourceCategory.objects.filter(is_active=True),
        "departments": Department.objects.select_related("campus").order_by("name"),
        "has_filters": bool(q or kind and not fixed_kind or any(chosen.values())),
        "querystring": params.urlencode(),
    })


@login_required
def browse(request):
    return _listing(request)


@login_required
def videos(request):
    return _listing(request, "video")


def _upload_gate(request):
    """Return a redirect when this user may not upload, otherwise None."""
    if request.user.can_upload:
        return None
    if request.user.is_moderator:
        messages.info(request, "Moderators review material. Uploading is for students and lecturers.")
    else:
        messages.warning(request, "Uploading opens once an administrator has verified your account.")
    return redirect("core:dashboard")


@login_required
@require_http_methods(["GET", "POST"])
def upload(request):
    blocked = _upload_gate(request)
    if blocked:
        return blocked
    form = ResourceUploadForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        resource = create_resource(
            user=request.user, uploaded=form.cleaned_data["file"], validated=form.validated,
            title=form.cleaned_data["title"].strip(), description=form.cleaned_data["description"],
            course=form.cleaned_data["course"], category=form.cleaned_data["category"],
            tags=form.cleaned_data["tags"])
        if resource.status == Resource.Status.REJECTED:
            messages.error(request, "This file failed the automatic security check and was not accepted.")
        else:
            messages.success(request, "Uploaded. A moderator will review it before it is shared.")
        return redirect("resources:mine")
    return render(request, "resources/upload.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def share_video(request):
    blocked = _upload_gate(request)
    if blocked:
        return blocked
    form = VideoSubmitForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        create_video(
            user=request.user, video_id=form.video_id, title=form.cleaned_data["title"],
            description=form.cleaned_data["description"], course=form.cleaned_data["course"],
            category=form.cleaned_data["category"], tags=form.cleaned_data["tags"])
        messages.success(request, "Video submitted. A moderator will watch it before it is shared.")
        return redirect("resources:mine")
    return render(request, "resources/share_video.html", {"form": form})


@login_required
def my_uploads(request):
    items = Resource.objects.filter(uploader=request.user).select_related("course", "category")
    return render(request, "resources/mine.html", {"items": items})


@login_required
def download_history(request):
    entries = (ResourceDownload.objects.filter(user=request.user)
               .select_related("resource", "resource__course")[:50])
    return render(request, "resources/history.html", {"entries": entries})


def _visible_or_404(request, pk):
    resource = get_object_or_404(Resource.objects.select_related("course", "category", "uploader"), pk=pk)
    if not resource.can_be_seen_by(request.user):
        raise Http404  # 404, not 403: do not reveal that a private item exists
    return resource


def _count_view(request, resource):
    """Count a video view once per browser session; own and unapproved views are ignored."""
    if not (resource.is_video and resource.is_approved and resource.uploader_id != request.user.id):
        return
    seen = set(request.session.get("viewed_videos", []))
    if str(resource.pk) in seen:
        return
    Resource.objects.filter(pk=resource.pk).update(view_count=F("view_count") + 1)
    resource.view_count += 1
    seen.add(str(resource.pk))
    request.session["viewed_videos"] = list(seen)[-200:]


@login_required
def detail(request, pk):
    resource = _visible_or_404(request, pk)
    _count_view(request, resource)
    related = (Resource.objects.approved().filter(course=resource.course, kind=resource.kind)
               .exclude(pk=resource.pk).select_related("course", "category")[:4])
    return render(request, "resources/detail.html", {
        "resource": resource, "can_download": bool(resource.file),
        "tags": resource.tags.all(), "related": related,
    })


@login_required
def download(request, pk):
    """Authorization happens here, in Django, for every download."""
    resource = _visible_or_404(request, pk)
    if not resource.file:
        raise Http404
    if resource.is_approved and resource.uploader_id != request.user.id:
        ResourceDownload.objects.create(resource=resource, user=request.user)
        Resource.objects.filter(pk=resource.pk).update(download_count=F("download_count") + 1)
    response = FileResponse(resource.file.open("rb"), as_attachment=True, filename=resource.original_filename)
    response["Content-Type"] = resource.mime_type
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
