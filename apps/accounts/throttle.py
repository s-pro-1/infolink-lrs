"""Small cache-based throttles: no extra dependency, good enough for v1.

Limits: the cache lives inside each server process, so with several gunicorn workers the
real limit is roughly (limit x workers). For stronger limits switch CACHES to Redis or the
database cache. See docs/ASSUMPTIONS.md.
"""
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 300


def client_ip(request):
    """The visitor's address. Behind a proxy (Render) REMOTE_ADDR is the proxy, so we read
    X-Forwarded-For, but only the entry added by OUR proxy: the visitor can add fake entries
    at the front of that header, never at the end."""
    hops = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if hops:
        parts = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.META.get("REMOTE_ADDR", "unknown")


def _key(request):
    return f"login-fail:{client_ip(request)}"


def too_many(name, request, limit, window):
    """Count one attempt for this visitor; True when they are over the limit."""
    key = f"rl:{name}:{client_ip(request)}"
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        count = 1
    return count > limit


class LoginThrottleMixin:
    def post(self, request, *args, **kwargs):
        if cache.get(_key(request), 0) >= MAX_ATTEMPTS:
            return HttpResponse(
                "Too many failed sign-in attempts. Please wait a few minutes and try again.", status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = _key(self.request)
        cache.add(key, 0, WINDOW_SECONDS)
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, WINDOW_SECONDS)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(_key(self.request))
        return super().form_valid(form)
