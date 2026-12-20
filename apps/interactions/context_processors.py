from django.utils.functional import SimpleLazyObject


def _ids(user):
    from .models import Bookmark
    return set(Bookmark.objects.filter(user=user).values_list("resource_id", flat=True))


def bookmarks(request):
    """`bookmarked_ids` lets every card show Save/Saved with one query, and only
    when a template actually uses it (lazy)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"bookmarked_ids": set()}
    return {"bookmarked_ids": SimpleLazyObject(lambda: _ids(user))}
