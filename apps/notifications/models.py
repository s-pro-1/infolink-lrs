from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        APPROVED = "approved", "Resource approved"
        REJECTED = "rejected", "Resource rejected"
        NEW_RELEVANT = "new_relevant", "New material for your course"
        ANNOUNCEMENT = "announcement", "Announcement"
        ACCOUNT = "account", "Account update"
        REPORT = "report", "Report update"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=14, choices=Kind.choices)
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=500, blank=True)
    url = models.CharField(max_length=300, blank=True, help_text="Internal path only, e.g. /resources/...")
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "is_read", "-created_at"])]

    def __str__(self):
        return f"{self.title} -> {self.user}"


class Announcement(models.Model):
    class Audience(models.TextChoices):
        ALL = "all", "Everyone"
        STUDENTS = "students", "Students"
        LECTURERS = "lecturers", "Lecturers"

    title = models.CharField(max_length=200)
    message = models.CharField(max_length=500)
    audience = models.CharField(max_length=10, choices=Audience.choices, default=Audience.ALL)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_count = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title
