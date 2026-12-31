from django.urls import path

from . import views

urlpatterns = [
    path("testimonials/", views.testimonials, name="testimonials"),
    path("blogs/", views.blogs, name="blogs"),
    path("camper-notes/", views.camper_notes, name="camper-notes"),
    path("camper-notes/<str:key>/", views.camper_note, name="camper-note"),
    path("gallery/", views.gallery, name="gallery"),
]
