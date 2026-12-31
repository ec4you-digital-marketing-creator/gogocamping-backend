from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.text import capfirst

from .models import Activity, Member


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    """Only the main admin (superuser) gets here."""

    list_display = ["name", "role", "user", "access", "assigned", "password"]
    readonly_fields = ["password"]
    fieldsets = [
        (None, {"fields": ["name", "role", "user", "password"]}),
        ("What they can see and change", {"fields": ["bookings", "bookings_edit", "revenue", "members", "pricing", "calendar", "events", "leads"]}),
        ("Which records", {"fields": ["booking_scope", "lead_scope", "gets_new_leads"]}),
    ]
    switches = ["bookings", "bookings_edit", "revenue", "members", "pricing", "calendar", "events", "leads"]

    @admin.display(description="access")
    def access(self, obj):
        names = [str(Member._meta.get_field(switch).verbose_name) for switch in self.switches if getattr(obj, switch)]
        return ", ".join(names).capitalize() or "Nothing yet"

    @admin.display(description="assigned now")
    def assigned(self, obj):
        return f"{obj.user.lead_set.count()} leads, {obj.user.booking_set.count()} bookings"

    @admin.display(description="password")
    def password(self, obj):
        if not obj.pk:
            return "You set it when you make the login."
        text = "Change password" if obj.user.has_usable_password() else "Set a password (they cannot log in before that)"
        return format_html('<a href="{}">{}</a>', reverse("admin:auth_user_password_change", args=[obj.user_id]), text)


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    """What the team changed. Like before, the main admin's own changes are not listed."""

    list_display = ["action_time", "who", "section", "record", "what"]
    list_display_links = None
    list_filter = [("user", admin.RelatedOnlyFieldListFilter), ("content_type", admin.RelatedOnlyFieldListFilter), "action_time"]
    search_fields = ["object_repr", "change_message"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).filter(user__is_superuser=False).select_related("user", "content_type")

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {"title": "What your team changed", "subtitle": "Your own changes are not listed", **(extra_context or {})})

    @admin.display(description="who", ordering="user")
    def who(self, obj):
        return obj.user.first_name or obj.user.get_username()

    @admin.display(description="page", ordering="content_type")
    def section(self, obj):
        model = obj.content_type and obj.content_type.model_class()
        return capfirst(model._meta.verbose_name_plural) if model else "-"

    @admin.display(description="record")
    def record(self, obj):
        link = obj.get_admin_url()
        return format_html('<a href="{}">{}</a>', link, obj.object_repr) if link and not obj.is_deletion() else obj.object_repr

    @admin.display(description="what")
    def what(self, obj):
        return "Deleted" if obj.is_deletion() else obj.get_change_message()
