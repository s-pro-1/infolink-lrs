"""Rules for bookmarks, ratings and reviews. Views stay thin and call these."""
from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone

from apps.core import audit
from apps.resources.models import Resource

from .models import Bookmark, Rating, Review

PRIOR_MEAN = 3.0    # what an unrated resource is assumed to be worth
PRIOR_WEIGHT = 3    # how many "imaginary" 3-star votes every resource starts with


class InteractionError(Exception):
    """Raised with a message that is safe to show to the user."""


def bayesian_score(avg, count):
    """(prior_weight*prior_mean + sum_of_ratings) / (prior_weight + count).
    Returns 0 when there are no ratings so unrated items sort last."""
    if not count:
        return 0.0
    return (PRIOR_WEIGHT * PRIOR_MEAN + avg * count) / (PRIOR_WEIGHT + count)


def rating_block_reason(user, resource):
    """Why this user may not rate/review this resource, or '' when they may."""
    if not user.is_authenticated or not user.is_active:
        return "Sign in to rate."
    if not resource.is_approved:
        return "Only approved resources can be rated."
    if not (user.is_student or user.is_lecturer):
        return "Moderators review material instead of rating it."
    if not user.is_verified:
        return "Ratings open once an administrator has verified your account."
    if resource.uploader_id == user.id:
        return "You cannot rate your own upload."
    return ""


def recompute_rating_summary(resource):
    agg = Rating.objects.filter(resource=resource).aggregate(avg=Avg("value"), n=Count("id"))
    count = agg["n"] or 0
    avg = float(agg["avg"] or 0)
    Resource.objects.filter(pk=resource.pk).update(
        avg_rating=round(avg, 3), rating_count=count, rating_score=round(bayesian_score(avg, count), 4))
    resource.avg_rating, resource.rating_count = round(avg, 3), count
    resource.rating_score = round(bayesian_score(avg, count), 4)


@transaction.atomic
def rate_resource(user, resource, value, text=""):
    reason = rating_block_reason(user, resource)
    if reason:
        raise InteractionError(reason)
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise InteractionError("Choose a rating from 1 to 5 stars.")
    if not 1 <= value <= 5:
        raise InteractionError("Choose a rating from 1 to 5 stars.")
    text = (text or "").strip()
    if len(text) > 1000:
        raise InteractionError("Please keep your review under 1000 characters.")

    Rating.objects.update_or_create(user=user, resource=resource, defaults={"value": value})
    review = Review.objects.filter(user=user, resource=resource).first()
    if text:
        if review:
            review.text = text  # a hidden review stays hidden after an edit
            review.save(update_fields=["text", "updated_at"])
        else:
            Review.objects.create(user=user, resource=resource, text=text)
    elif review and not review.is_hidden:
        review.delete()  # clearing the box removes the review (a hidden one stays on record)
    recompute_rating_summary(resource)


@transaction.atomic
def remove_rating(user, resource):
    Rating.objects.filter(user=user, resource=resource).delete()
    Review.objects.filter(user=user, resource=resource, is_hidden=False).delete()
    recompute_rating_summary(resource)


def toggle_bookmark(user, resource):
    """Returns True when the resource is now saved. Removing is always allowed;
    adding needs an approved resource that the user may see."""
    existing = Bookmark.objects.filter(user=user, resource=resource)
    if existing.exists():
        existing.delete()
        return False
    if not resource.is_approved:
        raise InteractionError("Only approved resources can be saved.")
    Bookmark.objects.get_or_create(user=user, resource=resource)
    return True


def hide_review(review, moderator):
    if not moderator.is_moderator:
        raise InteractionError("Only moderators can hide reviews.")
    review.is_hidden, review.hidden_by, review.hidden_at = True, moderator, timezone.now()
    review.save(update_fields=["is_hidden", "hidden_by", "hidden_at"])
    audit.record(moderator, "review.hide", review, f"on {review.resource.title}")


def restore_review(review, moderator):
    if not moderator.is_moderator:
        raise InteractionError("Only moderators can restore reviews.")
    review.is_hidden, review.hidden_by, review.hidden_at = False, None, None
    review.save(update_fields=["is_hidden", "hidden_by", "hidden_at"])
    audit.record(moderator, "review.restore", review, f"on {review.resource.title}")
