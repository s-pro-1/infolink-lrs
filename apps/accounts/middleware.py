from django.contrib import messages
from django.shortcuts import redirect

# Pages an account that is still waiting for approval may use.
_ALLOWED_PREFIXES = ("/accounts/", "/admin/", "/static/", "/health/", "/about/", "/dashboard/")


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
