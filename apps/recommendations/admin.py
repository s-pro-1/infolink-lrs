from django.contrib import admin

from .models import RecommendationInteraction


@admin.register(RecommendationInteraction)
class RecommendationInteractionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "source", "user", "resource")
    list_filter = ("kind", "source")
    readonly_fields = [f.name for f in RecommendationInteraction._meta.fields]

    def has_add_permission(self, request):
        return False
