from django.contrib import admin

from .models import Bookmark, Rating, Review


@admin.register(Rating)
class RatingAdmin(admin.ModelAdmin):
    list_display = ("resource", "user", "value", "updated_at")
    list_select_related = ("resource", "user")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("resource", "user", "is_hidden", "updated_at")
    list_filter = ("is_hidden",)


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("resource", "user", "created_at")
