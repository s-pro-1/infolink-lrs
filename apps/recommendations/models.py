from django.conf import settings
from django.db import models


class RecommendationInteraction(models.Model):
    """What was shown, clicked and viewed. Used to learn each user's tastes and
    to measure whether recommendations work. Old rows are purged on a schedule."""
    class Kind(models.TextChoices):
        IMPRESSION = "impression", "Shown"
        CLICK = "click", "Clicked"
        VIEW = "view", "Opened"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rec_interactions")
    resource = models.ForeignKey("resources.Resource", on_delete=models.CASCADE, related_name="rec_interactions")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    source = models.CharField(max_length=12, blank=True)  # foryou, videos, related, courses, popular, recent
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "kind", "-created_at"]),
            models.Index(fields=["resource", "kind"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.kind} {self.resource_id} by {self.user_id}"
