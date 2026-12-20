from django.contrib import admin

from . import services
from .models import Announcement, Notification


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    """Saving a NEW announcement sends it to the chosen audience once."""
    list_display = ("title", "audience", "created_by", "created_at", "sent_count")
    readonly_fields = ("created_by", "created_at", "sent_count")

    def save_model(self, request, obj, form, change):
        first_time = not change
        if first_time:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        if first_time:
            n = services.send_announcement(obj)
            self.message_user(request, f"Sent to {n} user(s).")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "kind", "title", "is_read", "created_at")
    list_filter = ("kind", "is_read")
