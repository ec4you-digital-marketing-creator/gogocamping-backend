import secrets
from urllib.parse import quote

from django import forms
from django.conf import settings
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.http import FileResponse, Http404
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from gogo.admin import preview
from team.base import AssignedAdmin, LoggedAdmin

from .booking import ADDED_BY_TEAM, MAX_CAMPERS, BookingError, booked_per_day, check_day, create_booking, get_settings, rate_for
from .models import Booking, CalendarDay, Child, Customer, Guest, KidsMenuItem, PriceTier, RentalPhoto, RentalSettings, TentPackage


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class GuestInline(ReadOnlyInline):
    model = Guest
    formfield_overrides = {models.CharField: {"widget": forms.TextInput(attrs={"size": 16})}}
    fields = ["who", "name", "age", "phone", "aadhaar_last4", "id_photos", "id_link"]
    readonly_fields = ["who", "aadhaar_last4", "id_photos", "id_link"]

    @admin.display(description="no.")
    def who(self, guest):
        if not guest.is_leader:
            return guest.number
        return "Team leader" if guest.number else "Team leader (not camping)"

    @admin.display(description="ID")
    def id_photos(self, guest):
        links = [(reverse("admin:rental_guest_id", args=[guest.pk, side]), label) for side, label in [("front", "Front"), ("back", "Back")] if getattr(guest, f"id_{side}")]
        return format_html_join(" · ", '<a href="{}" target="_blank">{}</a>', links) if links else "Not yet"

    @admin.display(description="upload link")
    def id_link(self, guest):
        link = f"{settings.WEBSITE_URL}/rental/id-upload/?k={guest.key}"
        if not guest.phone:
            return format_html('<a href="{}" target="_blank">Open</a>', link)
        message = f"Hi {guest}, please upload your ID for GOGOCamping booking {guest.booking.number}, check-in {guest.booking.trip_date:%d %b %Y}: {link}"
        return format_html('<a href="{}" target="_blank">Open</a> · <a href="https://wa.me/91{}?text={}" target="_blank" rel="noopener">Send on WhatsApp</a>', link, guest.phone, quote(message))


class ChildInline(ReadOnlyInline):
    model = Child
    readonly_fields = ["date_of_birth", "morning", "afternoon", "evening"]


class NewBookingForm(forms.ModelForm):
    """A booking taken on the phone: the same rules and prices as on the website."""

    camper_count = forms.IntegerField(label="Campers", min_value=1, max_value=MAX_CAMPERS)
    phone = forms.RegexField("^[0-9]{10}$", label="Phone", help_text="10 digits.", error_messages={"invalid": "Enter a 10-digit mobile number."})
    veg_meals = forms.IntegerField(label="Veg meals", min_value=0, initial=0, help_text="The others get non-veg.")

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["veg_meals"] > data["camper_count"]:
            self.add_error("veg_meals", "More veg meals than campers.")
        try:
            check_day(data["trip_date"], data["camper_count"], get_settings())
        except BookingError as error:
            self.add_error("trip_date", str(error))
        return data

    def create(self):
        data = self.cleaned_data
        count = data["camper_count"]
        return create_booking({
            "requestId": secrets.token_hex(16), "camperCount": count, "tripDate": data["trip_date"].isoformat(), "total": count * rate_for(count),
            "vegCount": data["veg_meals"], "nonVegCount": count - data["veg_meals"],
            "leadName": data["lead_name"], "phone": data["phone"], "email": data["email"], "paymentMethod": ADDED_BY_TEAM,
        })[0]


@admin.register(Booking)
class BookingAdmin(AssignedAdmin):
    """Bookings come from the rental page or are added by the team; here they are checked, changed and cancelled."""

    scope = "booking_scope"

    list_display = ["number", "trip_date", "leader", "camper_count", "price", "payment_status", "status", "ids"]
    list_editable = ["payment_status", "status"]
    list_filter = ["status", "payment_status", "trip_date"]
    search_fields = ["number", "lead_name", "phone", "email", "guests__name", "guests__phone"]
    date_hierarchy = "trip_date"
    actions = ["delete_ids"]
    inlines = [GuestInline, ChildInline]
    readonly_fields = [
        "number", "camper_count", "package_name", "veg_meals", "non_veg_meals", "events", "rate", "gst_percent", "gst_amount", "total",
        "payment_method", "policy_accepted_at", "created_at",
    ]
    fieldsets = [
        (None, {"fields": ["number", "status", "payment_status", "team_note"]}),
        ("Trip", {"fields": ["trip_date", "package_name", "camper_count", ("veg_meals", "non_veg_meals"), "events"]}),
        ("Team leader", {"fields": ["lead_name", ("phone", "alt_phone"), "email", "state", "whatsapp_updates"]}),
        ("Price", {"fields": ["rate", "total", ("gst_percent", "gst_amount"), "payment_method"]}),
        ("Dates", {"fields": ["created_at", "policy_accepted_at"]}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("guests")

    # ---- Adding one by hand ----

    def get_form(self, request, obj=None, **kwargs):
        return super().get_form(request, obj, **({} if obj else {"form": NewBookingForm}), **kwargs)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields if obj else []

    def get_inlines(self, request, obj):
        return self.inlines if obj else []

    def save_form(self, request, form, change):
        if change:
            return super().save_form(request, form, change)
        booking = form.create()
        form.save_m2m = lambda: None  # create_booking() saved everything
        for field in ["payment_status", "team_note", "assigned_to"]:
            if field in form.cleaned_data:
                setattr(booking, field, form.cleaned_data[field])
        if not request.user.is_superuser:
            booking.assigned_to = request.user
        return booking

    # ---- What this person may see ----

    def get_fieldsets(self, request, obj=None):
        owner = ["assigned_to"] if request.user.is_superuser else []
        if not obj:
            return [(None, {"fields": ["trip_date", "camper_count", "veg_meals", "lead_name", "phone", "email", "payment_status", "team_note", *owner]})]
        (title, first), *others = self.fieldsets
        if not request.user.has_perm("rental.view_amounts"):
            others = [part for part in others if part[0] != "Price"]
        return [(title, {"fields": [*first["fields"], *owner]}), *others]

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return fields if request.user.has_perm("rental.view_amounts") else [field for field in fields if field != "price"]

    @admin.display(description="team leader", ordering="lead_name")
    def leader(self, obj):
        return format_html("{}<br>{}", obj.lead_name, obj.phone)

    @admin.display(description="total", ordering="total")
    def price(self, obj):
        return f"₹{obj.total:,}"

    @admin.display(description="IDs")
    def ids(self, obj):
        guests = obj.guests.all()
        return f"{sum(1 for g in guests if g.id_uploaded_at or g.aadhaar_last4)} of {len(guests)}"

    @admin.action(description="Delete the ID photos of the selected bookings (after the trip)", permissions=["change"])
    def delete_ids(self, request, queryset):
        guests = Guest.objects.filter(booking__in=queryset, id_uploaded_at__isnull=False)
        count = len(guests)
        for guest in guests:
            guest.delete_id_files()
            guest.save()
        for booking in {guest.booking for guest in guests}:
            self.log_change(request, booking, "ID photos deleted")
        self.message_user(request, f"ID photos of {count} camper{'' if count == 1 else 's'} deleted.")

    def get_urls(self):
        view = self.admin_site.admin_view(self.id_view)
        return [path("id/<int:guest_id>/<str:side>/", view, name="rental_guest_id"), *super().get_urls()]

    def id_view(self, request, guest_id, side):
        if not self.has_view_permission(request):
            raise PermissionDenied
        guest = Guest.objects.filter(pk=guest_id, booking__in=self.get_queryset(request)).first()
        file = guest and {"front": guest.id_front, "back": guest.id_back}.get(side)
        if not file:
            raise Http404
        response = FileResponse(file.open("rb"), as_attachment=file.name.endswith(".pdf"))
        response["Cache-Control"] = "private, no-store"
        return response


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["name", "phone", "email", "google", "login_count", "last_login", "bookings"]
    search_fields = ["name", "phone", "email"]
    readonly_fields = ["phone", "first_login", "last_login", "login_count"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="Google login", boolean=True)
    def google(self, obj):
        return bool(obj.google_id)

    @admin.display(description="bookings")
    def bookings(self, obj):
        mine = {"phone": obj.phone} if obj.phone else {"email__iexact": obj.email}
        return Booking.objects.filter(**mine).count()


@admin.register(PriceTier)
class PriceTierAdmin(LoggedAdmin):
    list_display = ["from_people", "rate"]
    list_editable = ["rate"]
    actions = None  # no "delete selected": the last price must stay

    def has_delete_permission(self, request, obj=None):
        # Without a price nobody can book
        return super().has_delete_permission(request, obj) and (obj is None or PriceTier.objects.count() > 1)


class NoAddOrDelete(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RentalSettings)
class RentalSettingsAdmin(LoggedAdmin, NoAddOrDelete):
    """Everybody sees only the parts they may change; the UPI account is for the main admin."""

    parts = {
        "rental.manage_pricing": ("Price", {"fields": ["gst_percent"]}),
        "rental.manage_calendar": ("Calendar", {"fields": ["daily_capacity", "weekday_mode", "weekday_min_group"]}),
        "rental.manage_payment": ("UPI payment", {"fields": ["upi_id", "qr_code"]}),
    }

    def get_fieldsets(self, request, obj=None):
        return [part for permission, part in self.parts.items() if request.user.has_perm(permission)]

    def has_view_permission(self, request, obj=None):
        return bool(self.get_fieldsets(request))

    has_change_permission = has_view_permission


@admin.register(TentPackage)
class TentPackageAdmin(NoAddOrDelete):
    list_display = ["persons", "name", "description"]
    list_display_links = ["name"]


@admin.register(CalendarDay)
class CalendarDayAdmin(LoggedAdmin):
    list_display = ["date", "status", "note", "booked"]
    list_filter = ["status"]
    date_hierarchy = "date"

    @admin.display(description="campers booked")
    def booked(self, obj):
        return booked_per_day(trip_date=obj.date).get(obj.date, 0)


@admin.register(RentalPhoto)
class RentalPhotoAdmin(admin.ModelAdmin):
    list_display = ["photo", "caption", "order", "is_active"]
    list_display_links = ["photo", "caption"]
    list_editable = ["order", "is_active"]

    @admin.display(description="photo")
    def photo(self, obj):
        return preview(obj.thumb.url) if obj.thumb else "-"


@admin.register(KidsMenuItem)
class KidsMenuItemAdmin(admin.ModelAdmin):
    list_display = ["name", "meal", "is_veg", "order", "is_active"]
    list_editable = ["is_veg", "order", "is_active"]
    list_filter = ["meal", "is_veg", "is_active"]
