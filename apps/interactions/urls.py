from django.urls import path

from . import views

app_name = "interactions"
urlpatterns = [
    path("", views.saved, name="saved"),
    path("save/<uuid:pk>/", views.toggle_bookmark, name="toggle_bookmark"),
    path("rate/<uuid:pk>/", views.rate, name="rate"),
    path("rate/<uuid:pk>/remove/", views.remove_rating, name="remove_rating"),
    path("reviews/<int:pk>/hide/", views.hide_review, name="hide_review"),
    path("reviews/<int:pk>/restore/", views.restore_review, name="restore_review"),
]
