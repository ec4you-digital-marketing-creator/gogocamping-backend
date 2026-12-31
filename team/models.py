from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver


class Member(models.Model):
    """What somebody of the team may see and change in this admin (team/access.py).

    The main admin is a superuser: sees everything, and is not listed here.
    """

    class Scope(models.TextChoices):
        ALL = "all", "All of them"
        ASSIGNED = "assigned", "Only the ones assigned to them"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="member", verbose_name="login", limit_choices_to={"is_superuser": False},
        help_text="The username they log in with. + makes a new one.",
    )
    name = models.CharField(max_length=40)
    role = models.CharField(max_length=40)

    bookings = models.BooleanField(default=False, help_text="Bookings list and details, with the ID photos")
    bookings_edit = models.BooleanField("change bookings", default=False, help_text="Add, change status, delete (needs Bookings)")
    revenue = models.BooleanField("amounts", default=False, help_text="Prices paid (needs Bookings)")
    members = models.BooleanField("customers", default=False, help_text="Who logged in on the rental page")
    pricing = models.BooleanField("pricing & GST", default=False, help_text="Change prices on the booking page")
    calendar = models.BooleanField("calendar control", default=False, help_text="Open / close dates, campers per day")
    events = models.BooleanField(default=False, help_text="Add and edit events")
    leads = models.BooleanField(default=False, help_text="Leads, status and notes")

    booking_scope = models.CharField("which bookings", max_length=8, choices=Scope.choices, default=Scope.ALL)
    lead_scope = models.CharField("which leads", max_length=8, choices=Scope.choices, default=Scope.ASSIGNED)
    gets_new_leads = models.BooleanField("new leads go to them", default=False, help_text="Only one person: ticking it here takes it away from the other. Nobody ticked: you assign them.")

    class Meta:
        ordering = ["id"]
        verbose_name = "team member"

    def __str__(self):
        return self.name


@receiver(post_save, sender=Member)
def member_saved(instance, raw=False, **kwargs):
    if raw:
        return
    get_user_model().objects.filter(pk=instance.user_id).update(is_staff=True, first_name=instance.name)
    if instance.gets_new_leads:
        Member.objects.exclude(pk=instance.pk).update(gets_new_leads=False)


@receiver(post_delete, sender=Member)
def member_deleted(instance, **kwargs):
    get_user_model().objects.filter(pk=instance.user_id, is_superuser=False).update(is_staff=False)


class Activity(LogEntry):
    """Django's own admin log, shown as a page for the main admin."""

    class Meta:
        proxy = True
        verbose_name = verbose_name_plural = "activity"
