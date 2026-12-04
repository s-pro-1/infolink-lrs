from django.contrib import admin

from .models import Resource, ResourceCategory, ResourceDownload, ResourceTag


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "course", "uploader", "status", "scan_status", "created_at")
    list_filter = ("kind", "status", "scan_status", "category")
    search_fields = ("title", "uploader__username", "course__code")
    # Approval goes through the moderation screens so it is checked and audited.
    readonly_fields = ("status", "scan_status", "scan_detail", "reviewed_by", "reviewed_at", "sha256",
                       "file_size", "mime_type", "extension", "original_filename", "download_count", "file",
                       "kind", "video_id", "video_url", "thumbnail_url", "view_count")


admin.site.register(ResourceCategory)
admin.site.register(ResourceTag)
admin.site.register(ResourceDownload)
