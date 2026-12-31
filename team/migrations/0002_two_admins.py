"""Gopal and the Lead Admin, with the access they have on the website's admin panels.

Their logins have no password yet: nobody can use them before the main admin sets one.
"""
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import migrations

MEMBERS = [
    ("gopal", {
        "name": "Gopal", "role": "Bookings & Calendar", "booking_scope": "all", "lead_scope": "assigned",
        "bookings": True, "bookings_edit": True, "revenue": True, "members": True, "pricing": True, "calendar": True,
    }),
    ("leadadmin", {"name": "Lead Admin", "role": "Leads", "booking_scope": "assigned", "lead_scope": "assigned", "leads": True, "gets_new_leads": True}),
]


def add(apps, schema_editor):
    User, Member = apps.get_model(settings.AUTH_USER_MODEL), apps.get_model("team", "Member")
    for username, access in MEMBERS:
        user, is_new = User.objects.get_or_create(username=username, defaults={"password": make_password(None), "is_staff": True, "first_name": access["name"]})
        if is_new:  # a login that was there already is left alone
            Member.objects.create(user=user, **access)


class Migration(migrations.Migration):
    dependencies = [("team", "0001_initial"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
