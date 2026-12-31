"""Shared by the admin pages that the team works in."""
from functools import partial

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils.text import capfirst

from .access import visible


def shown(field, value):
    """A form value the way a person reads it."""
    if value in (None, "", []):
        return "empty"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if hasattr(field, "queryset"):
        value = value if hasattr(value, "pk") else field.queryset.filter(pk=value).first() or "empty"
        return person(value) if isinstance(value, get_user_model()) else str(value)
    for key, label in getattr(field, "choices", []):
        if str(key) == str(value):
            return str(label)
    text = " ".join(str(value).split())
    return text if len(text) <= 80 else f"{text[:80]}…"


def changes(form):
    """"Status: New → Contacted", for every changed field."""
    return [
        f"{capfirst(str(form.fields[name].label or name))}: {shown(form.fields[name], form.get_initial_for_field(form.fields[name], name))} → {shown(form.fields[name], form.cleaned_data.get(name))}"
        for name in form.changed_data if name in form.fields
    ]


class LoggedAdmin(admin.ModelAdmin):
    """The admin log says what a value was and what it is now."""

    def construct_change_message(self, request, form, formsets, add=False):
        parts = ["Added"] if add else changes(form)
        for formset in formsets or []:
            parts += [f"New {formset.model._meta.verbose_name}: {new}" for new in formset.new_objects]
            changed = [obj for obj, fields in formset.changed_objects]
            parts += [f"{row.instance}, {change}" for row in formset.initial_forms if row.instance in changed for change in changes(row)]
        return "; ".join(parts)

    def log_change(self, request, obj, message):
        if message:  # saved without a change: nothing to tell
            return super().log_change(request, obj, message)


def person(user):
    return user.first_name or user.get_username()


def team_users():
    return get_user_model().objects.filter(Q(is_superuser=True) | Q(member__isnull=False), is_active=True).order_by("id")


def assign_to(user, modeladmin, request, queryset):
    records = list(queryset.exclude(assigned_to=user) if user else queryset.exclude(assigned_to=None))
    for record in records:
        record.assigned_to = user
        record.save(update_fields=["assigned_to"])
        modeladmin.log_change(request, record, f"Assigned to: {person(user) if user else 'nobody'}")
    modeladmin.message_user(request, f"{len(records)} {'assigned to ' + person(user) if user else 'unassigned'}.")


class AssignedAdmin(LoggedAdmin):
    """Bookings and leads: each can be given to one person. Only the main admin does that."""

    scope = None

    def get_queryset(self, request):
        return visible(request.user, super().get_queryset(request).select_related("assigned_to"), self.scope)

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return [*fields, "owner"] if request.user.is_superuser else fields

    def get_list_filter(self, request):
        fields = super().get_list_filter(request)
        return [*fields, ("assigned_to", admin.RelatedOnlyFieldListFilter)] if request.user.is_superuser else fields

    def get_actions(self, request):
        actions = super().get_actions(request)
        if request.user.is_superuser:
            for user in team_users():
                actions[f"assign_{user.pk}"] = (partial(assign_to, user), f"assign_{user.pk}", f"Assign to {person(user)}")
            actions["assign_nobody"] = (partial(assign_to, None), "assign_nobody", "Assign to nobody")
        return actions

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name != "assigned_to":
            return super().formfield_for_foreignkey(db_field, request, **kwargs)
        field = super().formfield_for_foreignkey(db_field, request, queryset=team_users(), **kwargs)
        field.label_from_instance = person
        field.empty_label = "Nobody"
        return field

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        field = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "assigned_to" and field:
            for button in ["can_add_related", "can_change_related", "can_delete_related", "can_view_related"]:
                setattr(field.widget, button, False)
        return field

    @admin.display(description="assigned to", ordering="assigned_to")
    def owner(self, obj):
        return person(obj.assigned_to) if obj.assigned_to else "-"
