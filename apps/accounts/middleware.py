from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect

from .throttle import too_many

# Pages an account that is still waiting for approval may use.
_ALLOWED_PREFIXES = ("/accounts/", "/admin/", "/static/", "/health/", "/about/", "/dashboard/", "/privacy/", "/acceptable-use/")


class PendingApprovalMiddleware:
    """Only matters when REQUIRE_STUDENT_APPROVAL is on: students who are not yet
    verified can sign in and edit their profile, but cannot read material."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if (user.is_authenticated and not user.has_access and request.path != "/"
                and not request.path.startswith(_ALLOWED_PREFIXES)):
            messages.info(request, "Your account is waiting for approval. You can browse material once it is approved.")
            return redirect("core:dashboard")
        return self.get_response(request)


class RateLimitMiddleware:
    """Slows down abuse of the few public POST forms that cost us something:
    sign-ups, password-reset emails and the admin login (which has no throttle of its own)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and getattr(settings, "RATE_LIMITS_ENABLED", True):
            rule = settings.RATE_LIMITS.get(request.path)
            if rule and too_many(request.path, request, *rule):
                response = HttpResponse("Too many attempts. Please wait a while and try again.",
                                        status=429, content_type="text/plain")
                response["Retry-After"] = str(rule[1])
                return response
        return self.get_response(request)


class PermissionsPolicyMiddleware:
    """Tell the browser this site never needs the camera, microphone, location, etc."""
    POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Permissions-Policy", self.POLICY)
        return response
