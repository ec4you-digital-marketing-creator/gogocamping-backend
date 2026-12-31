from django.urls import path

from . import views

urlpatterns = [
    path("", views.rental, name="rental"),
    path("bookings/", views.bookings, name="rental-bookings"),
    path("bookings/<str:key>/", views.booking, name="rental-booking"),
    path("customers/", views.customers, name="rental-customers"),
    path("id/<str:key>/", views.guest_id, name="rental-id"),
]
