from django.conf import settings
from django.db import models
from django.db.models import Q


class Bookmark(models.Model):
    """A student's saved resource ("My library")."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookmarks")
    resource = models.ForeignKey("resources.Resource", on_delete=models.CASCADE, related_name="bookmarks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "resource"], name="uniq_bookmark")]

    def __str__(self):
        return f"{self.user} saved {self.resource}"


class Rating(models.Model):
    """One 1-5 star rating per user per resource."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings")
    resource = models.ForeignKey("resources.Resource", on_delete=models.CASCADE, related_name="ratings")
    value = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "resource"], name="uniq_rating"),
            models.CheckConstraint(condition=Q(value__gte=1, value__lte=5), name="rating_between_1_and_5"),
        ]

    def __str__(self):
        return f"{self.value}/5 by {self.user}"


class Review(models.Model):
    """Optional written review, one per user per resource. Moderators can hide
    a review; the author cannot un-hide it by editing."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    resource = models.ForeignKey("resources.Resource", on_delete=models.CASCADE, related_name="reviews")
    text = models.CharField(max_length=1000)
    is_hidden = models.BooleanField(default=False)
    hidden_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="+")
    hidden_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "resource"], name="uniq_review")]

    def __str__(self):
        return f"Review by {self.user} on {self.resource}"
