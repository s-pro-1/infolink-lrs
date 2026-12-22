from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.moderation.views import moderator_required
from apps.resources.models import Resource

from . import services
from .forms import RatingForm
from .models import Bookmark, Review
from .services import InteractionError


def _safe_next(request, fallback):
    """Only redirect back to our own pages (prevents open-redirect abuse)."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return target
    return fallback


def _resource_or_404(request, pk):
    resource = get_object_or_404(Resource, pk=pk)
    if not resource.can_be_seen_by(request.user):
        raise Http404
    return resource


@login_required
def saved(request):
    qs = (Bookmark.objects.filter(user=request.user, resource__status=Resource.Status.APPROVED)
          .select_related("resource", "resource__course", "resource__category"))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "interactions/saved.html", {"page": page})


@login_required
@require_POST
def toggle_bookmark(request, pk):
    resource = _resource_or_404(request, pk)
    try:
        now_saved = services.toggle_bookmark(request.user, resource)
        messages.success(request, "Saved to your library." if now_saved else "Removed from your library.")
    except InteractionError as exc:
        messages.error(request, str(exc))
    return redirect(_safe_next(request, reverse("resources:detail", args=[resource.pk])))


@login_required
@require_POST
def rate(request, pk):
    resource = _resource_or_404(request, pk)
    form = RatingForm(request.POST)
    if form.is_valid():
        try:
            services.rate_resource(request.user, resource, form.cleaned_data["value"], form.cleaned_data["text"])
            messages.success(request, "Thanks - your rating was saved.")
        except InteractionError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Choose a rating from 1 to 5 stars. Reviews can be up to 1000 characters.")
    return redirect("resources:detail", pk=resource.pk)


@login_required
@require_POST
def remove_rating(request, pk):
    resource = _resource_or_404(request, pk)
    services.remove_rating(request.user, resource)
    messages.success(request, "Your rating was removed.")
    return redirect("resources:detail", pk=resource.pk)


@moderator_required
@require_POST
def hide_review(request, pk):
    review = get_object_or_404(Review.objects.select_related("resource", "resource__course"), pk=pk)
    if not request.user.moderates_department(review.resource.course.department_id):
        raise Http404
    services.hide_review(review, request.user)
    messages.success(request, "Review hidden.")
    return redirect("resources:detail", pk=review.resource_id)


@moderator_required
@require_POST
def restore_review(request, pk):
    review = get_object_or_404(Review.objects.select_related("resource", "resource__course"), pk=pk)
    if not request.user.moderates_department(review.resource.course.department_id):
        raise Http404
    services.restore_review(review, request.user)
    messages.success(request, "Review restored.")
    return redirect("resources:detail", pk=review.resource_id)
