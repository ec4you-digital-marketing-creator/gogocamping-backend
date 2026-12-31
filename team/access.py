"""Who may do what: the switches of a team member become Django permissions here."""
from django.contrib.auth.backends import BaseBackend

from .models import Member


def every(model):
    app, name = model.split(".")
    return [f"{app}.{action}_{name}" for action in ["view", "add", "change", "delete"]]


# The manage_… and view_amounts ones are asked for in rental/admin.py
PERMISSIONS = {
    "bookings": ["rental.view_booking", "rental.view_guest", "rental.view_child"],
    "bookings_edit": ["rental.add_booking", "rental.change_booking", "rental.delete_booking", "rental.change_guest", "rental.delete_guest", "rental.delete_child"],
    "revenue": ["rental.view_amounts"],
    "members": ["rental.view_customer"],
    "pricing": [*every("rental.pricetier"), "rental.manage_pricing"],
    "calendar": [*every("rental.calendarday"), "rental.manage_calendar"],
    "events": every("events.event"),
    "leads": ["leads.view_lead", "leads.add_lead", "leads.change_lead", "leads.view_leadnote", "leads.add_leadnote"],
}
NEEDS_BOOKINGS = ["bookings_edit", "revenue"]


def member_of(user):
    """The Member of a logged-in user, or None. Asked once per request."""
    if not hasattr(user, "_team_member"):
        user._team_member = Member.objects.filter(user_id=user.pk).first()
    return user._team_member


def permissions_of(member):
    return {
        permission
        for switch, permissions in PERMISSIONS.items()
        if getattr(member, switch) and (member.bookings or switch not in NEEDS_BOOKINGS)
        for permission in permissions
    }


class TeamBackend(BaseBackend):
    def get_user_permissions(self, user_obj, obj=None):
        member = member_of(user_obj) if user_obj.is_active and user_obj.pk and obj is None else None
        return permissions_of(member) if member else set()

    def has_module_perms(self, user_obj, app_label):
        return any(permission.startswith(f"{app_label}.") for permission in self.get_user_permissions(user_obj))


def visible(user, records, scope):
    """The bookings or leads this person sees; `scope` is "booking_scope" or "lead_scope"."""
    if user.is_superuser:
        return records
    member = member_of(user)
    if member and getattr(member, scope) == Member.Scope.ALL:
        return records
    return records.filter(assigned_to=user)
