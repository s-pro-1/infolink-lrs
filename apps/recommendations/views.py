from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


@login_required
def for_you(request):
    """The picks now live on the dashboard (Home). Old links and bookmarks still work."""
    return redirect("core:dashboard")
