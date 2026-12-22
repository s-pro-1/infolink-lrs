from django.conf import settings
from django.db import models
from django.db.models import Q


class ResourceReport(models.Model):
    """A user telling moderators that an approved resource has a problem."""
    class Reason(models.TextChoices):
        WRONG = "wrong_content", "Wrong or misleading content"
        OFFENSIVE = "offensive", "Offensive or inappropriate"
        COPYRIGHT = "copyright", "Copyright or not allowed to share"
        PRIVATE = "private_info", "Contains private personal information"
        BROKEN = "broken", "Broken or unreadable"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    resource = models.ForeignKey("resources.Resource", on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    details = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    handled_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]
        constraints = [
            models.UniqueConstraint(fields=["resource", "reporter"], condition=Q(status="open"),
                                    name="one_open_report_per_user_and_resource"),
        ]

    def __str__(self):
        return f"Report on {self.resource_id} ({self.reason}, {self.status})"
