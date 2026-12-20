from django.utils.functional import SimpleLazyObject


def unread(request):
    """Unread-notification count for the nav badge (one query, only if used)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"unread_notifications": 0}
    from .services import unread_count
    return {"unread_notifications": SimpleLazyObject(lambda: unread_count(user))}
