from django import forms
from django.conf import settings
from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from gogo.admin import preview
from team.base import LoggedAdmin

from .models import Event


def picture_url(name):
    return f"{settings.WEBSITE_URL}/assests/figma/{name}.jpg"


class EventForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date is before the start date.")
        if data.get("button") != Event.Button.FREE and not data.get("seats"):
            self.add_error("seats", "Enter the total spots.")
        return data


@admin.register(Event)
class EventAdmin(LoggedAdmin):
    form = EventForm
    list_display = ["photo", "name", "start_date", "state", "button", "spots", "page"]
    list_display_links = ["photo", "name"]
    list_filter = ["status", "category", "button"]
    search_fields = ["name", "tagline"]
    radio_fields = {"picture": admin.HORIZONTAL}
    fieldsets = [
        (None, {"fields": ["name", ("category", "status"), ("start_date", "end_date"), "button", "seats"]}),
        ("Text", {"fields": ["tagline", "description", "highlights"]}),
        ("Photo", {"fields": ["picture", "own_photo"]}),
    ]

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "picture":
            kwargs["choices"] = [(key, format_html('{} <span class="help">{}</span>', preview(picture_url(key)), label)) for key, label in db_field.choices]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    @admin.display(description="photo")
    def photo(self, obj):
        return preview(obj.own_photo.url if obj.own_photo else picture_url(obj.picture))

    @admin.display(description="on the website")
    def state(self, obj):
        if obj.status != Event.Status.PUBLISHED:
            return "Draft"
        return "Live" if (obj.end_date or obj.start_date) >= timezone.localdate() else "Past"

    @admin.display(description="signed up")
    def spots(self, obj):
        return "-" if obj.button == Event.Button.FREE else f"{obj.booked} of {obj.seats}"

    @admin.display(description="page")
    def page(self, obj):
        return format_html('<a href="{}/events/{}/" target="_blank">Open</a>', settings.WEBSITE_URL, obj.slug)
