from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from . import engine, tracking


@login_required
def for_you(request):
    user = request.user
    ctx = engine.build_context(user)
    sections = {
        "foryou": engine.recommended_for_you(user, 8),
        "videos": engine.recommended_videos(user, 4),
        "courses": engine.resources_for_courses(user, 4),
        "popular": engine.popular(4),
        "recent": engine.recently_added(4),
    }
    for source, items in sections.items():
        tracking.record_impressions(user, items, source)
    return render(request, "recommendations/for_you.html", {
        "cold_start": not (ctx.has_profile_signals or ctx.has_behavior_signals),
        "sections": sections, "src": "foryou",
    })
