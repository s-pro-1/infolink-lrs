"""Content-based recommendation engine.

Every candidate resource gets a score made of small, explainable parts:

  course match + program match + department match + level match
  + interest keywords + behaviour affinity (what you saved/rated/downloaded/opened)
  + popularity + recency + quality (Bayesian rating)

The weights come from settings.RECOMMENDATION_WEIGHTS, so they can be tuned
without touching this file. Each part that contributed also produces a short
human reason ("it matches your course ..."), shown on the card.

No machine-learning library is used on purpose: the logic can be read, tested
and explained line by line. Collaborative filtering needs far more users than
one college department will have at the start.
"""
import math
from collections import Counter
from dataclasses import dataclass, field

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from apps.interactions.models import Bookmark, Rating
from apps.resources.models import Resource, ResourceDownload

from .models import RecommendationInteraction as RI

DEFAULT_WEIGHTS = {
    "course": 40, "program": 25, "department": 15, "level": 10,
    "interest": 8, "interest_cap": 3, "behavior": 2.0,
    "popularity": 5, "recency": 5, "recency_days": 60, "quality": 4,
}
BEHAVIOR_CAP = 10          # raw affinity points counted per resource before the multiplier
BEHAVIOR_WEIGHTS = {"bookmark": 3, "rating": 3, "download": 2, "view": 1}
POPULARITY_SATURATION = 50  # downloads+views at which the popularity bonus is full


def weights():
    """Merged at call time so settings overrides (and tests) take effect immediately."""
    return {**DEFAULT_WEIGHTS, **getattr(settings, "RECOMMENDATION_WEIGHTS", {})}


# --------------------------------------------------------------------------- user context
@dataclass
class UserContext:
    user: object
    course_ids: set = field(default_factory=set)
    program_id: int = None
    department_id: int = None
    level: int = None
    interests: list = field(default_factory=list)
    tag_affinity: Counter = field(default_factory=Counter)
    category_affinity: Counter = field(default_factory=Counter)
    exclude_ids: set = field(default_factory=set)
    viewed_ids: set = field(default_factory=set)

    @property
    def has_profile_signals(self):
        return bool(self.course_ids or self.program_id or self.department_id or self.level or self.interests)

    @property
    def has_behavior_signals(self):
        return bool(self.tag_affinity or self.category_affinity)


def build_context(user):
    ctx = UserContext(user=user)
    if user.is_student:
        ctx.course_ids = set(user.enrollments.values_list("course_id", flat=True))
        profile = getattr(user, "student_profile", None)
        if profile:
            ctx.program_id, ctx.department_id = profile.program_id, profile.department_id
            ctx.level = profile.current_level
            ctx.interests = [i for i in profile.interest_list() if len(i) >= 3]

    def learn(resource_ids, points):
        if not resource_ids:
            return
        for r in Resource.objects.filter(pk__in=resource_ids).prefetch_related("tags"):
            ctx.category_affinity[r.category_id] += points
            for t in r.tags.all():
                ctx.tag_affinity[t.id] += points

    saved = set(Bookmark.objects.filter(user=user).values_list("resource_id", flat=True))
    rated = dict(Rating.objects.filter(user=user).values_list("resource_id", "value"))
    downloaded = set(ResourceDownload.objects.filter(user=user).values_list("resource_id", flat=True))
    ctx.viewed_ids = set(RI.objects.filter(user=user, kind=RI.Kind.VIEW).values_list("resource_id", flat=True))
    learn(saved, BEHAVIOR_WEIGHTS["bookmark"])
    learn({rid for rid, v in rated.items() if v >= 4}, BEHAVIOR_WEIGHTS["rating"])
    learn(downloaded, BEHAVIOR_WEIGHTS["download"])
    learn(ctx.viewed_ids, BEHAVIOR_WEIGHTS["view"])
    # Already saved/rated/downloaded resources are never recommended again.
    ctx.exclude_ids = saved | set(rated) | downloaded
    return ctx


def has_personal_signals(user):
    ctx = build_context(user)
    return ctx.has_profile_signals or ctx.has_behavior_signals


# --------------------------------------------------------------------------- scoring
def _candidates(ctx, kind=None):
    w = weights()
    n = getattr(settings, "RECOMMENDATION_CANDIDATES", 500)
    base = Resource.objects.approved().exclude(uploader=ctx.user)
    if kind:
        base = base.filter(kind=kind)
    base = base.select_related("course", "category").prefetch_related("tags")

    picked = {}
    personal = Q()
    if ctx.course_ids:
        personal |= Q(course_id__in=ctx.course_ids)
    if ctx.program_id:
        personal |= Q(course__programs=ctx.program_id)
    if ctx.department_id:
        personal |= Q(course__department_id=ctx.department_id)
    batches = []
    if personal:
        batches.append(base.filter(personal).distinct().order_by("-created_at")[:n])
    batches.append(base.order_by("-created_at")[:100])
    batches.append(base.annotate(pop=F("download_count") + F("view_count")).order_by("-pop", "-created_at")[:100])
    for batch in batches:
        for r in batch:
            picked.setdefault(r.pk, r)
    return list(picked.values())


def score_resource(resource, ctx, now=None):
    """Return (score, personal, clauses). `clauses` is ordered by points, biggest first."""
    w, now = weights(), now or timezone.now()
    parts = []  # (points, verb, object)
    personal = False
    course = resource.course

    if resource.course_id in ctx.course_ids:
        parts.append((w["course"], "matches", f"your course {course.title}"))
    if ctx.program_id and course.programs.filter(pk=ctx.program_id).exists():
        parts.append((w["program"], "matches", "your program"))
    if ctx.department_id and course.department_id == ctx.department_id:
        parts.append((w["department"], "matches", "your department"))
    if ctx.level and course.level == ctx.level:
        parts.append((w["level"], "matches", "your year level"))

    if ctx.interests:
        haystack = " ".join([resource.title, resource.description or "", resource.category.name,
                             *[t.name for t in resource.tags.all()]]).lower()
        hits = [i for i in ctx.interests if i in haystack][: int(w["interest_cap"])]
        if hits:
            parts.append((w["interest"] * len(hits), "matches", f"your interest in {hits[0]}"))

    if ctx.has_behavior_signals:
        raw = ctx.category_affinity.get(resource.category_id, 0) + sum(
            ctx.tag_affinity.get(t.id, 0) for t in resource.tags.all())
        raw = min(raw, BEHAVIOR_CAP)
        if raw:
            parts.append((raw * w["behavior"], "is", "similar to material you saved, rated or opened"))

    personal = bool(parts)

    # general signals: never make something "personal", only break ties and pad
    popularity = resource.download_count + resource.view_count
    pop_ratio = min(1.0, math.log1p(popularity) / math.log1p(POPULARITY_SATURATION))
    if pop_ratio:
        parts.append((w["popularity"] * pop_ratio, "is", "popular with students" if pop_ratio >= .5 else ""))
    age_days = max(0, (now - resource.created_at).days)
    fresh = max(0.0, 1 - age_days / max(1, w["recency_days"]))
    if fresh:
        parts.append((w["recency"] * fresh, "was", "added recently" if age_days <= 14 else ""))
    if resource.rating_count >= 3 and resource.rating_score > 3:
        q = min(1.0, (resource.rating_score - 3) / 2)
        parts.append((w["quality"] * q, "is", "highly rated" if resource.rating_score >= 4 else ""))

    score = sum(p for p, _, _ in parts)
    clauses = [(v, o) for p, v, o in sorted(parts, key=lambda x: -x[0]) if o]
    return score, personal, clauses


def explain(clauses):
    """'Recommended because it matches your course Databases and is popular with students'."""
    if not clauses:
        return ""
    text, last_verb = "Recommended because it", None
    for i, (verb, obj) in enumerate(clauses[:2]):
        if i == 0:
            text += f" {verb} {obj}"
        elif verb == last_verb:
            text += f" and {obj}"
        else:
            text += f" and {verb} {obj}"
        last_verb = verb
    return text


def recommended_for_you(user, limit=8, kind=None):
    """Ranked list of approved resources (each with .reason and .rec_score).
    Personal matches always come before general padding (cold-start safe)."""
    ctx = build_context(user)
    ranked = []
    for r in _candidates(ctx, kind):
        if r.pk in ctx.exclude_ids or (r.is_video and r.pk in ctx.viewed_ids):
            continue
        score, personal, clauses = score_resource(r, ctx)
        r.rec_score, r.reason, r.is_personal = round(score, 2), explain(clauses), personal
        ranked.append(r)
    ranked.sort(key=lambda r: (not r.is_personal, -r.rec_score, -r.created_at.timestamp(), str(r.pk)))
    return ranked[:limit]


def recommended_videos(user, limit=6):
    return recommended_for_you(user, limit=limit, kind=Resource.Kind.VIDEO)


# --------------------------------------------------------------------------- simple lists
def resources_for_courses(user, limit=8):
    if not user.is_student:
        return []
    ids = list(user.enrollments.values_list("course_id", flat=True))
    qs = (Resource.objects.approved().filter(course_id__in=ids).exclude(uploader=user)
          .select_related("course", "category").order_by("-created_at")[:limit])
    items = list(qs)
    for r in items:
        r.reason = f"For your course {r.course.code}"
    return items


def popular(limit=8):
    return list(Resource.objects.approved().select_related("course", "category")
                .annotate(pop=F("download_count") + F("view_count"))
                .filter(pop__gt=0).order_by("-pop", "-created_at")[:limit])


def recently_added(limit=8):
    return list(Resource.objects.approved().select_related("course", "category").order_by("-created_at")[:limit])


def related_resources(resource, limit=4):
    """Same course and kind first; then anything that shares a tag. Approved only."""
    base = Resource.objects.approved().exclude(pk=resource.pk).select_related("course", "category")
    same = list(base.filter(course=resource.course, kind=resource.kind)
                .order_by("-rating_score", "-created_at")[:limit])
    if len(same) >= limit:
        return same
    tag_ids = list(resource.tags.values_list("id", flat=True))
    if tag_ids:
        have = [r.pk for r in same]
        more = (base.filter(tags__in=tag_ids).exclude(pk__in=have).distinct()
                .order_by("-rating_score", "-created_at")[: limit - len(same)])
        same.extend(more)
    return same
